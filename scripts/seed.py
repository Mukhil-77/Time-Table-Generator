"""Insert sample data through the services' own REST APIs (in-process): 5 departments, 40 faculty, 90 subjects, 15 classes,
26 rooms, college timings, a generated + published timetable, demo users and two substitutions.

    python scripts/seed.py              sample data + generated timetable (demo workspace only)
    python scripts/seed.py --no-generate  sample data only
    python scripts/seed.py --clear      wipe every service database (the app starts empty)
"""
import sys
from datetime import date, timedelta

from common import add_paths, load_env

load_env()
add_paths()
import logging  # noqa: E402

logging.disable(logging.INFO)
from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import Session, delete  # noqa: E402

from tt_common.security import create_token  # noqa: E402

import academic_service.main as acad  # noqa: E402
import auth_service.main as auth  # noqa: E402
import schedule_service.main as sch  # noqa: E402
from academic_service.demo import load_demo  # noqa: E402

TENANT = 1  # the seeded demo workspace; other workspaces are created by people signing up and are never touched
TOKEN = "Bearer " + create_token(0, "admin", "Seed script", None, None, TENANT)
H = {"Authorization": TOKEN}
ROM = {1: "I", 2: "II", 3: "III", 4: "IV"}

CONFIG = {"start": "08:55", "dur": 50, "durs": [55, 55, 55, 55, 50, 50, 50], "n": 7, "days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], "fill": True, "autoEnd": True, "end": "16:15",
          "note": "Mentor Hour: 08.45 AM to 08.55 AM on all working days",
          "breaks": [{"name": "Tea Break", "after": 2, "mins": 20}, {"name": "Lunch Break", "after": 4, "mins": 50}],
          "college": {"name": "KPR Institute of Engineering and Technology", "addr": "Arasur, Coimbatore \u2013 641 407", "ay": "2025 \u2013 2026 (Even)", "wef": "22.06.2026 (V1)"}}


def wipe():
    """Remove the demo workspace's data only (other colleges' workspaces are never touched)."""
    with Session(auth.engine) as s:
        s.exec(delete(auth.AuditLog).where(auth.AuditLog.tenant_id == TENANT))
        s.exec(delete(auth.User).where(auth.User.tenant_id == TENANT, auth.User.email != "admin@college.edu"))
        s.commit()
    with Session(sch.engine) as s:
        for m in (sch.Substitution, sch.Timetable):
            s.exec(delete(m).where(m.tenant_id == TENANT))
        s.exec(delete(sch.Setting).where(sch.Setting.key == f"config:{TENANT}"))
        s.commit()
    with Session(acad.engine) as s:
        for m in (acad.ClassGroup, acad.Subject, acad.Faculty, acad.Room, acad.Department):
            s.exec(delete(m).where(m.tenant_id == TENANT))
        s.commit()


def post(c, path, body, ok=(200, 201)):
    r = c.post(path, headers=H, json=body)
    if r.status_code not in ok:
        raise SystemExit(f"POST {path} failed: {r.status_code} {r.text[:200]}")
    return r.json()


def main():
    args = sys.argv[1:]
    import os
    remote = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or next((v for k, v in os.environ.items() if k.endswith("_DATABASE_URL")), "")
    if remote and not remote.startswith("sqlite") and "--force" not in args:
        raise SystemExit("A hosted database is configured (DATABASE_URL). Seeding WIPES it first.\nRe-run with --force if you really want that, e.g.  python scripts/seed.py --force")
    with TestClient(acad.app) as a, TestClient(sch.app) as s, TestClient(auth.app) as u:
        wipe()
        if "--clear" in args:
            print("All data removed. The app will start empty (admin account is kept).")
            return
        with Session(acad.engine) as ses:
            counts = load_demo(ses, TENANT, (acad.Department, acad.Room, acad.ClassGroup, acad.Subject, acad.Faculty))
        snap = a.get("/snapshot", headers=H).json()
        fac_aiml = [f for f in snap["faculty"] if f["abbr"] == "JT"]
        r = s.put("/config", headers=H, json=CONFIG)
        assert r.status_code == 200, r.text
        for body in ({"name": "Timetable Coordinator", "email": "coordinator@college.edu", "role": "coordinator", "password": "coord1234"},
                     {"name": "Ms. Jithumol Thankachan", "email": "jt@college.edu", "role": "faculty", "password": "faculty1234", "faculty_id": fac_aiml[0]["id"] if fac_aiml else None}):
            u.post("/users", headers=H, json=body)
        print("Inserted " + ", ".join(f"{v} {k}" for k, v in counts.items()) + ", 26 rooms.")
        if "--no-generate" not in args:
            print("Generating the timetable with the CP-SAT solver (about 30 seconds)...")
            sch.snapshot.__globals__["call"] = lambda svc, path, token=None, **k: a.get(path, headers=H)
            sch._snap.clear()
            g = s.post("/timetables/generate", headers=H, json={"name": "Even Semester 2025-26 (V1)", "academic_year": "2025-26", "term": "Even"})
            if g.status_code != 201:
                raise SystemExit(f"Generation failed: {g.text[:300]}")
            tid = g.json()["id"]
            p = s.post(f"/timetables/{tid}/publish", headers=H)
            print(f"Timetable v{tid}: {g.json()['stats']['status']}, issues={len(g.json()['issues'])}, publish={p.status_code}")
            tt = s.get(f"/timetables/{tid}", headers=H).json()["tt"]
            d = date.today()
            for off in range(1, 8):
                day = d + timedelta(days=off)
                if day.weekday() < 6:
                    break
            cid = next(iter(tt))
            made = 0
            for di, row in enumerate(tt[cid]):
                for pi, cell in enumerate(row):
                    if made < 2 and cell and cell["s"] != "FREE" and day.weekday() == di:
                        busy = {f for g_ in tt.values() for f in (g_[di][pi]["f"] if g_[di][pi] else [])}
                        sub = next((f["id"] for f in snap["faculty"] if f["dept_id"] == next(d["id"] for d in snap["departments"] if d["code"] == "AIML") and str(f["id"]) not in busy), None)
                        if sub:
                            r = s.post("/substitutions", headers=H, json={"date": day.isoformat(), "class_id": int(cid), "period": pi + 1, "original_faculty_id": int(cell["f"][0]),
                                                                          "substitute_faculty_id": sub, "reason": "On duty leave", "status": "approved"})
                            made += r.status_code == 201
        print("Done. Sign in as admin@college.edu (password: ADMIN_PASSWORD from your .env, default admin123). Demo users: coordinator@college.edu / coord1234, jt@college.edu / faculty1234 - delete or change them on a real deployment.")


if __name__ == "__main__":
    main()
