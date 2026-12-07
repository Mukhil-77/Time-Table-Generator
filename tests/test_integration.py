"""In-process integration: academic + schedule + report + gateway talk to each other through a fake network."""
import asyncio
import types

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from conftest import hdr
from tt_common import settings

A = hdr("admin")
apps: dict = {}


def fake_call(service, path, token=None, method="GET", json=None, params=None, timeout=20.0, tenant=None):
    h = {"Authorization": token} if token else {"X-Service-Token": settings.SERVICE_TOKEN, "X-Tenant-Id": str(tenant or 1)}
    r = apps[service].request(method, path, headers=h, json=json, params=params)
    if r.status_code >= 400:
        raise HTTPException(r.status_code, r.json().get("detail", r.text))
    return r


@pytest.fixture(scope="module")
def net():
    import academic_service.main as acad
    import auth_service.main as auth
    import report_service.main as rep
    import schedule_service.main as sch
    sch.call = fake_call
    rep.call = fake_call
    sch._snap.clear()
    sch.snapshot.__globals__["call"] = fake_call
    with TestClient(acad.app) as a, TestClient(sch.app) as s, TestClient(rep.app) as r, TestClient(auth.app) as u:
        from sqlmodel import Session, delete
        with Session(acad.engine) as ses:  # isolate from rows other test modules created
            for m in (acad.ClassGroup, acad.Subject, acad.Faculty, acad.Room, acad.Department):
                ses.exec(delete(m))
            ses.commit()
        with Session(sch.engine) as ses:
            for m in (sch.Substitution, sch.Timetable):
                ses.exec(delete(m))
            ses.commit()
        apps.update(academic=a, schedule=s, report=r, auth=u)
        yield apps


def seed(a):
    d = a.post("/departments", headers=A, json={"code": "AIML", "name": "AI and ML"}).json()["id"]
    rooms = [a.post("/rooms", headers=A, json={"name": n, "type": t}).json()["id"] for n, t in (("Room 1", "classroom"), ("Room 2", "classroom"), ("Lab 1", "lab"))]
    fac = [a.post("/faculty", headers=A, json={"abbr": ab, "name": nm, "dept_id": d}).json()["id"] for ab, nm in (("JT", "Ms. Jithumol"), ("GP", "Mr. Pandiya"), ("SN", "Mr. Nandhagopal"))]
    for code, name, t, h, f, j in (("AM1", "Deep Learning", "T", 4, fac[:2], False), ("AM2", "Cloud", "T", 4, fac[1:], False), ("AM3", "DL Lab", "L", 4, [fac[0], fac[2]], True)):
        assert a.post("/subjects", headers=A, json={"code": code, "name": name, "dept_id": d, "year": 4, "type": t, "hours": h, "faculty_ids": f, "joint": j}).status_code == 201
    for sec in ("A", "B"):
        assert a.post("/classes", headers=A, json={"dept_id": d, "year": 4, "section": sec, "room_id": rooms[0] if sec == "A" else rooms[1], "mentor": "Ms. Kiruthiga K", "semester_text": "IV / S7 (Even)"}).status_code == 201
    return d


def test_end_to_end_across_services(net):
    seed(net["academic"])
    g = net["schedule"].post("/timetables/generate", headers=A, json={"name": "Odd 2026", "academic_year": "2026-27"})
    assert g.status_code == 201, g.text
    tid = g.json()["id"]
    assert net["schedule"].post(f"/timetables/{tid}/publish", headers=A).status_code == 200
    r = net["report"]
    d = r.get("/dashboard", headers=A).json()
    assert d["counts"]["classes"] == 2 and d["timetable"]["status"] == "published" and d["timetable"]["issues"] == 0
    assert d["workload"]["lectures"] == 2 * 8 and d["workload"]["labs"] == 2 * 4 and all(d["checks"].values())
    assert d["workload"]["total"] == 2 * 6 * 7 and any(x["pct"] > 0 for x in d["rooms"])
    w = r.get("/workload", headers=A).json()
    assert w["timetable_id"] == tid and sum(x["periods"] for x in w["items"]) > 0
    rooms = r.get("/rooms", headers=A).json()["items"]
    assert any(x["name"].startswith("Lab") and x["used"] > 0 for x in rooms)
    pdf = r.get("/export/pdf", headers=A, params={"kind": "class"})
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert r.get("/export/pdf", headers=A, params={"kind": "faculty", "ids": "1,2"}).content[:4] == b"%PDF"
    assert r.get("/export/xlsx", headers=A).content[:2] == b"PK"
    assert r.get("/export/doc", headers=A).status_code == 400
    assert r.get("/dashboard").status_code == 401


def test_gateway_proxies_authenticates_and_protects(net):
    import gateway.main as gw
    ports = {8101: "auth", 8102: "academic", 8103: "schedule", 8104: "report"}

    class Router(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            svc = ports[request.url.port]
            r = net[svc].request(request.method, request.url.raw_path.decode(), headers={k: v for k, v in request.headers.items() if k.lower() in ("authorization", "content-type")}, content=request.content)
            return httpx.Response(r.status_code, headers={"content-type": r.headers.get("content-type", "application/json")}, content=r.content)

    gw._client = httpx.AsyncClient(transport=Router())
    c = TestClient(gw.app)
    tok = c.post("/api/auth/login", json={"email": "admin@college.edu", "password": "admin123"}).json()["access_token"]
    H = {"Authorization": f"Bearer {tok}"}
    assert c.get("/api/academic/departments", headers=H).json()["total"] >= 1
    assert c.get("/api/academic/departments").status_code == 401
    assert c.get("/api/academic/departments", headers={"Authorization": "Bearer junk"}).status_code == 401
    assert c.post("/api/auth/audit", headers={**H}, json={"service": "x", "action": "y", "entity": "z"}).status_code == 403  # internal only
    assert c.get("/api/academic/departments", headers={**H, "X-Service-Token": settings.SERVICE_TOKEN}).status_code == 200  # header is stripped, JWT still required
    assert c.get("/api/nope/x", headers=H).status_code == 404
    r = c.get("/api/academic/departments", headers=H)
    assert r.headers["x-frame-options"] == "DENY" and "default-src 'self'" in r.headers["content-security-policy"]
    spa = c.get("/some/spa/route")  # unknown front-end routes fall back to the SPA shell (or a JSON hint if it is not built)
    assert (spa.status_code == 200 and 'id="root"' in spa.text) or spa.status_code == 404
    assert c.get("/api/unknown-thing").status_code in (401, 404)
