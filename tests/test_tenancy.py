"""Workspace isolation: every college that signs up gets its own data; nothing is visible or reachable across workspaces."""
import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from conftest import hdr
from tt_common import settings

apps: dict = {}


def fake_call(service, path, token=None, method="GET", json=None, params=None, timeout=20.0, tenant=None):
    h = {"Authorization": token} if token else {"X-Service-Token": settings.SERVICE_TOKEN, "X-Tenant-Id": str(tenant or 1)}
    r = apps[service].request(method, path, headers=h, json=json, params=params)
    if r.status_code >= 400:
        raise HTTPException(r.status_code, r.json().get("detail", r.text))
    return r


@pytest.fixture(scope="module")
def world():
    import academic_service.main as acad
    import auth_service.main as auth
    import report_service.main as rep
    import schedule_service.main as sch
    old = (sch.call, rep.call)
    sch.call = rep.call = fake_call
    sch._snap.clear()
    with TestClient(acad.app) as a, TestClient(sch.app) as s, TestClient(rep.app) as r, TestClient(auth.app) as u:
        apps.update(academic=a, schedule=s, report=r, auth=u)
        yield apps
    sch.call, rep.call = old


def signup(world, org, email, pw="password123"):
    r = world["auth"].post("/signup", json={"organization": org, "name": f"Owner of {org}", "email": email, "password": pw})
    assert r.status_code == 201, r.text
    j = r.json()
    return {"Authorization": "Bearer " + j["access_token"]}, j["user"]


@pytest.fixture(scope="module")
def A(world):
    return signup(world, "Alpha College", "owner@alpha.edu")


@pytest.fixture(scope="module")
def B(world):
    return signup(world, "Beta Institute", "owner@beta.edu")


def populate(a, h, ab="JT"):
    d = a.post("/departments", headers=h, json={"code": "CSE", "name": "Computer Science"}).json()["id"]
    f1 = a.post("/faculty", headers=h, json={"abbr": ab, "name": "Teacher One", "dept_id": d}).json()["id"]
    f2 = a.post("/faculty", headers=h, json={"abbr": ab + "2", "name": "Teacher Two", "dept_id": d}).json()["id"]
    a.post("/rooms", headers=h, json={"name": "Room 1", "type": "classroom"})
    a.post("/rooms", headers=h, json={"name": "Lab 1", "type": "lab"})
    sid = a.post("/subjects", headers=h, json={"code": "CS101", "name": "Programming", "dept_id": d, "year": 1, "hours": 4, "faculty_ids": [f1, f2]}).json()["id"]
    cid = a.post("/classes", headers=h, json={"dept_id": d, "year": 1, "section": "A"}).json()["id"]
    return dict(dept=d, f1=f1, f2=f2, subject=sid, cls=cid)


def test_signup_signin_rules(world, A):
    h, u = A
    assert u["role"] == "admin" and u["tenant_name"] == "Alpha College"
    dup = world["auth"].post("/signup", json={"organization": "Other", "name": "Someone", "email": "OWNER@alpha.edu", "password": "password123"})
    assert dup.status_code == 409 and "sign in" in dup.json()["detail"]
    assert world["auth"].post("/signup", json={"organization": "X Y", "name": "Zed Zed", "email": "z@z.io", "password": "short"}).status_code == 422
    assert world["auth"].post("/signup", json={"organization": "X Y", "name": "Zed Zed", "email": "nope", "password": "password123"}).status_code == 422
    ok = world["auth"].post("/login", json={"email": "owner@alpha.edu", "password": "password123"})
    assert ok.status_code == 200 and ok.json()["user"]["tenant_name"] == "Alpha College"
    assert world["auth"].post("/login", json={"email": "owner@alpha.edu", "password": "wrong-password"}).status_code == 401


def test_tokens_without_a_workspace_are_rejected(world):
    from tt_common import settings
    old = jwt.encode({"sub": "1", "role": "admin", "name": "x", "exp": 9999999999}, settings.JWT_SECRET, algorithm="HS256")
    assert world["academic"].get("/departments", headers={"Authorization": "Bearer " + old}).status_code == 401


def test_same_codes_in_two_workspaces_and_no_cross_visibility(world, A, B):
    a = world["academic"]
    ia, ib = populate(a, A[0]), populate(a, B[0])  # identical codes (CSE, CS101, JT, Room 1) in both workspaces must not clash
    for h, ids in ((A[0], ia), (B[0], ib)):
        assert [x["id"] for x in a.get("/departments", headers=h).json()["items"]] == [ids["dept"]]
        assert a.get("/subjects", headers=h).json()["total"] == 1 and a.get("/faculty", headers=h).json()["total"] == 2 and a.get("/rooms", headers=h).json()["total"] == 2
        snap = a.get("/snapshot", headers=h).json()
        assert [d["id"] for d in snap["departments"]] == [ids["dept"]] and len(snap["classes"]) == 1
    # still unique INSIDE a workspace
    assert a.post("/departments", headers=A[0], json={"code": "cse", "name": "Dup in same workspace"}).status_code == 409
    # B's rows do not exist for A: get / patch / delete / bulk delete
    for path, key in (("/departments", "dept"), ("/faculty", "f1"), ("/subjects", "subject"), ("/classes", "cls")):
        i = ib[key]
        assert a.get(f"{path}/{i}", headers=A[0]).status_code == 404
        assert a.patch(f"{path}/{i}", headers=A[0], json={"name": "hacked"} if path != "/classes" else {"strength": 1}).status_code == 404
        assert a.delete(f"{path}/{i}", headers=A[0]).status_code == 404
        assert a.post(f"{path}/bulk-delete", headers=A[0], json={"ids": [i]}).json()["deleted"] == []
    assert a.get(f"/subjects/{ib['subject']}", headers=B[0]).json()["name"] == "Programming"  # B's data untouched


def test_foreign_keys_cannot_point_into_another_workspace(world, A, B):
    a = world["academic"]
    ia = a.get("/snapshot", headers=A[0]).json()
    ib = a.get("/snapshot", headers=B[0]).json()
    b_dept, b_fac, b_room = ib["departments"][0]["id"], ib["faculty"][0]["id"], ib["rooms"][0]["id"]
    assert a.post("/classes", headers=A[0], json={"dept_id": b_dept, "year": 2, "section": "Z"}).status_code == 422
    assert a.post("/classes", headers=A[0], json={"dept_id": ia["departments"][0]["id"], "year": 2, "section": "Z", "room_id": b_room}).status_code == 422
    assert a.post("/subjects", headers=A[0], json={"code": "X1", "name": "Stolen dept", "dept_id": b_dept, "year": 1}).status_code == 422
    assert a.post("/subjects", headers=A[0], json={"code": "X2", "name": "Stolen faculty", "dept_id": ia["departments"][0]["id"], "year": 1, "faculty_ids": [b_fac]}).status_code == 422
    assert a.post("/faculty", headers=A[0], json={"abbr": "ZZ", "name": "Cross dept", "dept_id": b_dept}).status_code == 422
    sid = ia["subjects"][0]["id"]
    assert a.patch(f"/subjects/{sid}", headers=A[0], json={"faculty_ids": [b_fac]}).status_code == 422
    assert a.patch(f"/subjects/{sid}", headers=A[0], json={"dept_id": b_dept}).status_code == 422


def test_users_and_audit_are_per_workspace(world, A, B):
    u = world["auth"]
    a_users = u.get("/users", headers=A[0]).json()["items"]
    assert [x["email"] for x in a_users] == ["owner@alpha.edu"]
    made = u.post("/users", headers=A[0], json={"name": "Alpha Coordinator", "email": "coord@alpha.edu", "role": "coordinator", "password": "password123"})
    assert made.status_code == 201
    assert [x["email"] for x in u.get("/users", headers=B[0]).json()["items"]] == ["owner@beta.edu"]
    assert u.patch(f"/users/{made.json()['id']}", headers=B[0], json={"role": "admin"}).status_code == 404
    assert u.delete(f"/users/{made.json()['id']}", headers=B[0]).status_code == 404
    svc = {"X-Service-Token": settings.SERVICE_TOKEN}
    u.post("/audit", headers=svc, json={"tenant_id": A[1]["tenant_id"], "service": "academic", "action": "create", "entity": "Department", "detail": "alpha-only"})
    assert any(x["detail"] == "alpha-only" for x in u.get("/audit", headers=A[0], params={"size": 100}).json()["items"])
    assert not any(x["detail"] == "alpha-only" for x in u.get("/audit", headers=B[0], params={"size": 100}).json()["items"])


def test_schedule_data_and_config_are_isolated(world, A, B):
    s = world["schedule"]
    cfgB0 = s.get("/config", headers=B[0]).json()
    body = {k: cfgB0[k] for k in ("start", "dur", "durs", "n", "days", "fill", "autoEnd", "end", "note", "breaks", "college")}
    assert s.put("/config", headers=A[0], json={**body, "n": 5, "breaks": [{"name": "Lunch", "after": 3, "mins": 30}]}).status_code == 200
    assert s.get("/config", headers=A[0]).json()["n"] == 5 and s.get("/config", headers=B[0]).json()["n"] == 7  # B keeps its own settings
    g = s.post("/timetables/generate", headers=A[0], json={"name": "Alpha timetable"})
    assert g.status_code == 201, g.text
    tid = g.json()["id"]
    assert s.get("/timetables", headers=A[0]).json()["total"] == 1 and s.get("/timetables", headers=B[0]).json()["total"] == 0
    assert s.get(f"/timetables/{tid}", headers=B[0]).status_code == 404
    assert s.post(f"/timetables/{tid}/publish", headers=B[0]).status_code == 404
    assert s.post(f"/timetables/{tid}/validate", headers=B[0]).status_code == 404
    assert s.delete(f"/timetables/{tid}", headers=B[0]).status_code == 404
    assert s.put(f"/timetables/{tid}/cell", headers=B[0], json={"class_id": 1, "day": 0, "period": 0, "subject_id": "FREE"}).status_code == 404
    assert s.post(f"/timetables/{tid}/move", headers=B[0], json={"class_id": 1, "src": [0, 0], "dst": [0, 1]}).status_code == 404
    # B generates its OWN timetable right after A (cache must be per workspace): it sees only B's class, never A's
    gb = s.post("/timetables/generate", headers=B[0], json={"name": "Beta timetable"})
    assert gb.status_code == 201
    tb = s.get(f"/timetables/{gb.json()['id']}", headers=B[0]).json()
    ids_b = {c["id"] for c in world["academic"].get("/snapshot", headers=B[0]).json()["classes"]}
    assert {int(k) for k in tb["tt"]} == ids_b and tb["config"]["n"] == 7
    assert s.post(f"/timetables/{tid}/publish", headers=A[0]).status_code == 200
    assert s.post(f"/timetables/{gb.json()['id']}/publish", headers=B[0]).status_code == 200  # each workspace has its OWN published timetable
    assert s.get(f"/timetables/{tid}", headers=A[0]).json()["status"] == "published"


def test_substitutions_are_isolated_and_validated(world, A, B):
    s, a = world["schedule"], world["academic"]
    sa = a.get("/snapshot", headers=A[0]).json()
    sb = a.get("/snapshot", headers=B[0]).json()
    tt = s.get("/timetables", headers=A[0], params={"status": "published"}).json()["items"][0]["id"]
    grid = s.get(f"/timetables/{tt}", headers=A[0]).json()["tt"][str(sa["classes"][0]["id"])]
    d, p, cell = next((d, p, c) for d, r in enumerate(grid) for p, c in enumerate(r) if c and c["s"] != "FREE")
    days = {0: "2026-12-07", 1: "2026-12-08", 2: "2026-12-09", 3: "2026-12-10", 4: "2026-12-11"}
    orig = int(cell["f"][0])
    sub = next(f["id"] for f in sa["faculty"] if f["id"] != orig)
    body = {"date": days[d], "class_id": sa["classes"][0]["id"], "period": p + 1, "original_faculty_id": orig, "substitute_faculty_id": sub}
    assert s.post("/substitutions", headers=A[0], json=body).status_code == 201
    assert s.get("/substitutions", headers=A[0]).json()["total"] == 1 and s.get("/substitutions", headers=B[0]).json()["total"] == 0
    # B cannot create a substitution using A's class / faculty ids
    assert s.post("/substitutions", headers=B[0], json=body).status_code == 422
    assert s.post("/substitutions", headers=B[0], json={**body, "class_id": sb["classes"][0]["id"]}).status_code == 422


def test_reports_and_exports_are_isolated(world, A, B):
    r, s = world["report"], world["schedule"]
    ta = s.get("/timetables", headers=A[0]).json()["items"][0]["id"]
    da = r.get("/dashboard", headers=A[0]).json()
    assert da["counts"]["classes"] == 1 and da["timetable"]["id"] == ta
    C = signup(world, "Gamma Academy", "owner@gamma.edu")  # brand-new, empty workspace
    dc = r.get("/dashboard", headers=C[0]).json()
    assert dc["counts"] == {"departments": 0, "classes": 0, "faculty": 0, "subjects": 0, "rooms": 0} and dc["timetable"] is None
    assert r.get("/export/pdf", headers=C[0]).status_code == 404
    assert r.get("/export/pdf", headers=C[0], params={"tid": ta}).status_code == 404  # A's timetable id is unreachable for C
    assert r.get("/workload", headers=C[0], params={"tid": ta}).status_code == 404
    assert r.get("/export/pdf", headers=A[0]).content[:4] == b"%PDF"


def test_sample_college_loads_only_into_empty_workspace(world, B):
    a = world["academic"]
    D = signup(world, "Delta University", "owner@delta.edu")
    assert a.post("/demo-data", headers=B[0]).status_code == 409  # B already has data
    assert a.post("/demo-data", headers=hdr("coordinator", tid=D[1]["tenant_id"])).status_code == 403
    before = a.get("/snapshot", headers=B[0]).json()
    r = a.post("/demo-data", headers=D[0])
    assert r.status_code == 201 and r.json() == {"departments": 5, "faculty": 40, "subjects": 90, "classes": 15}
    snap = a.get("/snapshot", headers=D[0]).json()
    assert len(snap["rooms"]) == 26 and len(snap["classes"]) == 15
    assert a.post("/demo-data", headers=D[0]).status_code == 409
    assert a.get("/snapshot", headers=B[0]).json() == before  # nobody else changed
    # the sample college is fully usable: a clash-free timetable can be generated for it
    g = world["schedule"].post("/timetables/generate", headers=D[0], json={"name": "Sample", "time_limit": 15})
    assert g.status_code == 201 and g.json()["issues"] == []
