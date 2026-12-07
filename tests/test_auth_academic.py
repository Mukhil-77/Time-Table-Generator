from conftest import hdr
from tt_common import settings


def test_login_me_and_bad_password(auth_client):
    r = auth_client.post("/login", json={"email": "admin@college.edu", "password": "admin123"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "admin" and "password_hash" not in r.json()["user"]
    tok = r.json()["access_token"]
    assert auth_client.get("/me", headers={"Authorization": f"Bearer {tok}"}).json()["email"] == "admin@college.edu"
    assert auth_client.post("/login", json={"email": "admin@college.edu", "password": "nope"}).status_code == 401
    assert auth_client.get("/me").status_code == 401


def test_login_throttle(auth_client):
    for _ in range(5):
        auth_client.post("/login", json={"email": "ghost@x.io", "password": "bad"})
    assert auth_client.post("/login", json={"email": "ghost@x.io", "password": "bad"}).status_code == 429


def test_user_crud_and_rbac(auth_client):
    a = hdr("admin")
    assert auth_client.get("/users", headers=hdr("faculty")).status_code == 403
    r = auth_client.post("/users", headers=a, json={"name": "Coord One", "email": "Coord@College.edu", "role": "coordinator", "password": "secret123"})
    assert r.status_code == 201 and r.json()["email"] == "coord@college.edu" and "password_hash" not in r.json()
    uid = r.json()["id"]
    assert auth_client.post("/users", headers=a, json={"name": "Dup", "email": "coord@college.edu", "password": "secret123"}).status_code == 409
    assert auth_client.post("/users", headers=a, json={"name": "NoPw", "email": "n@x.io"}).status_code == 422
    assert auth_client.post("/users", headers=a, json={"name": "Bad", "email": "bad", "password": "secret123"}).status_code == 422
    assert auth_client.post("/login", json={"email": "coord@college.edu", "password": "secret123"}).status_code == 200
    assert auth_client.patch(f"/users/{uid}", headers=a, json={"role": "faculty"}).json()["role"] == "faculty"
    assert auth_client.patch(f"/users/{uid}", headers=a, json={"role": "wizard"}).status_code == 422
    assert auth_client.delete(f"/users/{uid}", headers=a).status_code == 204
    assert auth_client.get(f"/users/{uid}", headers=a).status_code == 404
    admin_id = auth_client.get("/users", headers=a, params={"role": "admin"}).json()["items"][0]["id"]
    assert auth_client.delete(f"/users/{admin_id}", headers=a).status_code == 409  # last admin is protected


def test_audit_requires_service(auth_client):
    body = {"tenant_id": 1, "service": "academic", "action": "create", "entity": "Department", "detail": "CSE"}
    assert auth_client.post("/audit", json=body, headers=hdr("admin")).status_code == 403
    assert auth_client.post("/audit", json=body, headers={"X-Service-Token": settings.SERVICE_TOKEN}).status_code == 201
    r = auth_client.get("/audit", headers=hdr("admin"), params={"service": "academic"}).json()
    assert r["total"] >= 1 and r["items"][0]["detail"] == "CSE"


def test_academic_crud_flow(acad_client):
    a = hdr("admin")
    d = acad_client.post("/departments", headers=a, json={"code": "cs-e", "name": "Computer Science"})
    assert d.status_code == 201 and d.json()["code"] == "CSE"
    did = d.json()["id"]
    assert acad_client.post("/departments", headers=a, json={"code": "CSE", "name": "Again"}).status_code == 409
    assert acad_client.post("/departments", headers=hdr("faculty"), json={"code": "X1", "name": "Nope"}).status_code == 403
    assert acad_client.get("/departments").status_code == 401
    f1 = acad_client.post("/faculty", headers=a, json={"abbr": "ak", "name": "Dr Arun", "dept_id": did}).json()
    f2 = acad_client.post("/faculty", headers=a, json={"abbr": "ds", "name": "Ms Divya", "dept_id": did}).json()
    assert f1["abbr"] == "AK"
    s = acad_client.post("/subjects", headers=a, json={"code": "cs201", "name": "Data Structures", "dept_id": did, "year": 2, "hours": 4, "faculty_ids": [f1["id"], f2["id"]]})
    assert s.status_code == 201 and s.json()["faculty_ids"] == [f1["id"], f2["id"]]
    assert acad_client.post("/subjects", headers=a, json={"code": "cs202", "name": "Odd Lab", "dept_id": did, "year": 2, "type": "L", "hours": 3}).status_code == 422
    assert acad_client.post("/subjects", headers=a, json={"code": "cs203", "name": "Ghost faculty", "dept_id": did, "year": 2, "faculty_ids": [999]}).status_code == 422
    assert acad_client.post("/subjects", headers=a, json={"code": "cs204", "name": "No dept", "dept_id": 999, "year": 2}).status_code == 422
    c = acad_client.post("/classes", headers=a, json={"dept_id": did, "year": 2, "section": "a"})
    assert c.status_code == 201 and c.json()["section"] == "A"
    assert acad_client.post("/classes", headers=a, json={"dept_id": did, "year": 2, "section": "A"}).status_code == 409
    assert acad_client.delete(f"/departments/{did}", headers=a).status_code == 409  # in use
    assert "eligible teacher" in acad_client.delete(f"/faculty/{f1['id']}", headers=a).json()["detail"]
    # partial update + re-validation of the merged record
    assert acad_client.patch(f"/subjects/{s.json()['id']}", headers=a, json={"hours": 5}).json()["hours"] == 5
    assert acad_client.patch(f"/subjects/{s.json()['id']}", headers=a, json={"type": "L"}).status_code == 422  # 5 hours lab -> odd
    snap = acad_client.get("/snapshot", headers=hdr("faculty")).json()
    assert [len(snap[k]) for k in ("departments", "classes", "subjects", "faculty")] == [1, 1, 1, 2]


def test_list_search_sort_filter_paginate_bulk(acad_client):
    a = hdr("admin")
    for i in range(7):
        acad_client.post("/rooms", headers=a, json={"name": f"Room {300 + i}", "type": "lab" if i % 3 == 0 else "classroom", "capacity": 40 + i})
    r = acad_client.get("/rooms", headers=a, params={"size": 3, "page": 2, "sort": "capacity", "order": "desc"}).json()
    assert r["total"] == 7 and len(r["items"]) == 3 and r["items"][0]["capacity"] == 43
    assert acad_client.get("/rooms", headers=a, params={"type": "lab"}).json()["total"] == 3
    assert acad_client.get("/rooms", headers=a, params={"q": "305"}).json()["total"] == 1
    assert acad_client.post("/rooms", headers=a, json={"name": "Weird", "type": "castle"}).status_code == 422
    ids = [x["id"] for x in acad_client.get("/rooms", headers=a, params={"type": "lab"}).json()["items"]]
    res = acad_client.post("/rooms/bulk-delete", headers=a, json={"ids": ids}).json()
    assert sorted(res["deleted"]) == sorted(ids) and acad_client.get("/rooms", headers=a).json()["total"] == 4
