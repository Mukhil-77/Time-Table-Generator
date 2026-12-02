"""Insert sample data through the services' own REST APIs (in-process): 5 departments, 40 faculty, 90 subjects, 15 classes,
26 rooms, college timings, a generated + published timetable, demo users and two substitutions.

    python scripts/seed.py              sample data + generated timetable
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

TOKEN = "Bearer " + create_token(0, "admin", "Seed script", None)
H = {"Authorization": TOKEN}
ROM = {1: "I", 2: "II", 3: "III", 4: "IV"}

DEPS = [("CSE", "Computer Science and Engineering", "CS"), ("IT", "Information Technology", "IT"), ("AIML", "Artificial Intelligence and Machine Learning", "AM"),
        ("AIDS", "Artificial Intelligence and Data Science", "AD"), ("CSBS", "Computer Science and Business Systems", "CB")]
FACULTY = {
    "CSE": "Dr. Arun Kumar R:AK|Ms. Divya S:DS|Mr. Prakash M:PM|Dr. Lakshmi N:LN|Mr. Suresh Babu K:SBK|Ms. Meena P:MP|Dr. Rajesh T:RT|Ms. Kavitha V:KV",
    "IT": "Dr. Senthil Kumar:SK|Ms. Nithya R:NR|Mr. Vignesh A:VA|Dr. Priya Darshini:PD|Mr. Karthik S:KS|Ms. Anitha J:AJ|Mr. Gokul M:GM|Ms. Revathi B:RB",
    "AIML": "Ms. Jithumol Thankachan:JT|Mr. Pandiya Rajan G:GP|Mr. Nandhagopal S:SN|Dr. Karthick Panneerselvam:KP|Mr. Anish Antony:AA|Ms. Kiruthiga K:KK|Dr. Meera S:MS|Mr. Harish V:HV",
    "AIDS": "Dr. Ramesh Babu:RBU|Ms. Sangeetha M:SM|Mr. Dinesh Kumar:DK|Ms. Pavithra L:PL|Dr. Vimal Raj:VR|Ms. Harini S:HS|Mr. Tamilselvan P:TP|Ms. Janani K:JK",
    "CSBS": "Dr. Balaji N:BN|Ms. Keerthy R:RK|Ms. Bharani S:SB|Mr. Yogesh D:YD|Ms. Monisha R:RM|Dr. Elango C:EC|Ms. Abibharathi S:SA|Mr. Saravanan T:ST",
}
COURSES = {  # per year: 4 theory, 1 professional elective (PEC), 1 laboratory
    "CSE": {2: "Data Structures|Discrete Mathematics|Digital Principles|Object Oriented Programming|Python for Engineers|Data Structures Laboratory",
            3: "Operating Systems|Database Management Systems|Computer Networks|Theory of Computation|Web Technologies|DBMS Laboratory",
            4: "Compiler Design|Cloud Computing|Software Project Management|Cyber Security|Big Data Analytics|Cloud Computing Laboratory"},
    "IT": {2: "Programming in C++|Probability and Statistics|Computer Organization|Java Programming|Information Theory|Java Laboratory",
           3: "Software Engineering|Data Communication|Web Application Development|Mobile Computing|IoT Fundamentals|Web Development Laboratory",
           4: "Information Security|Cloud Services|Machine Learning Basics|DevOps Practices|Blockchain Technology|DevOps Laboratory"},
    "AIML": {2: "Linear Algebra for AI|Data Structures for ML|Python Programming|Statistics for ML|Database Systems|Python Laboratory",
             3: "Machine Learning|Deep Learning I|Natural Language Processing|Computer Vision Basics|Optimization Techniques|Machine Learning Laboratory",
             4: "Deep Learning II|Cloud and Big Data Analytics|Object Detection and Face Recognition|Exploratory Data Analysis|Reinforcement Learning|Deep Learning II Laboratory"},
    "AIDS": {2: "Data Science Foundations|Discrete Structures|Advanced Python|Probability Theory|Relational Databases|Data Science Laboratory",
             3: "Data Mining|Statistical Inference|Big Data Frameworks|Data Visualization|Time Series Analysis|Data Mining Laboratory",
             4: "Predictive Analytics|Text Analytics|Business Intelligence|Ethics in AI|Streaming Analytics|Analytics Laboratory"},
    "CSBS": {2: "Business Communication|Financial Accounting|Data Structures|Operations Research|Principles of Management|Programming Laboratory",
             3: "Enterprise Systems|Marketing Research|Database Technologies|Business Analytics|Supply Chain Systems|Enterprise Systems Laboratory",
             4: "Digital Transformation|Corporate Finance|Cloud Platforms|Strategic Management|Fintech Systems|Cloud Platforms Laboratory"},
}
CONFIG = {"start": "08:55", "dur": 50, "durs": [55, 55, 55, 55, 50, 50, 50], "n": 7, "days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], "fill": True, "autoEnd": True, "end": "16:15",
          "note": "Mentor Hour: 08.45 AM to 08.55 AM on all working days",
          "breaks": [{"name": "Tea Break", "after": 2, "mins": 20}, {"name": "Lunch Break", "after": 4, "mins": 50}],
          "college": {"name": "KPR Institute of Engineering and Technology", "addr": "Arasur, Coimbatore \u2013 641 407", "ay": "2025 \u2013 2026 (Even)", "wef": "22.06.2026 (V1)"}}


def wipe():
    with Session(auth.engine) as s:
        s.exec(delete(auth.AuditLog))
        s.exec(delete(auth.User).where(auth.User.email != "admin@college.edu"))
        s.commit()
    with Session(sch.engine) as s:
        for m in (sch.Substitution, sch.Timetable, sch.Setting):
            s.exec(delete(m))
        s.commit()
    with Session(acad.engine) as s:
        for m in (acad.ClassGroup, acad.Subject, acad.Faculty, acad.Room, acad.Department):
            s.exec(delete(m))
        s.commit()


def post(c, path, body, ok=(200, 201)):
    r = c.post(path, headers=H, json=body)
    if r.status_code not in ok:
        raise SystemExit(f"POST {path} failed: {r.status_code} {r.text[:200]}")
    return r.json()


def main():
    args = sys.argv[1:]
    with TestClient(acad.app) as a, TestClient(sch.app) as s, TestClient(auth.app) as u:
        wipe()
        if "--clear" in args:
            print("All data removed. The app will start empty (admin account is kept).")
            return
        rooms = [post(a, "/rooms", {"name": f"Room {301 + i}", "type": "classroom", "capacity": 60, "building": "Main Block"})["id"] for i in range(16)]
        for i in range(10):
            post(a, "/rooms", {"name": f"Lab {i + 1}", "type": "lab", "capacity": 40, "building": "Lab Block"})
        fac_ids, ri = {}, 0
        for code, name, dp in DEPS:
            dep = post(a, "/departments", {"code": code, "name": name})["id"]
            fac = [post(a, "/faculty", {"abbr": x.split(":")[1], "name": x.split(":")[0], "dept_id": dep, "email": f"{x.split(':')[1].lower()}@college.edu"})["id"] for x in FACULTY[code].split("|")]
            fac_ids[code] = fac
            for y in (2, 3, 4):
                for i, nm in enumerate(COURSES[code][y].split("|")):
                    lab = i == 5
                    f = [fac[(i + 2 * y) % 8], fac[(i + 2 * y + (1 if lab else 3)) % 8]]
                    post(a, "/subjects", {"code": f"U21{dp}{y}{i + 1:02d}", "name": nm, "dept_id": dep, "year": y, "type": "L" if lab else "T", "category": "L" if lab else ("PEC" if i == 4 else "T"),
                                          "hours": 4, "credits": 2 if lab else 3, "joint": lab, "faculty_ids": f})
                mentor = FACULTY[code].split("|")[y].split(":")[0]
                post(a, "/classes", {"dept_id": dep, "year": y, "section": "A", "strength": 60, "room_id": rooms[ri], "hall": f"{ROM[y]} {code}", "mentor": f"{mentor}, Assistant Professor I / {code}",
                                     "semester_text": f"{ROM[y]} / S{2 * y - 1} (Even)"})
                ri += 1
        r = s.put("/config", headers=H, json=CONFIG)
        assert r.status_code == 200, r.text
        for body in ({"name": "Timetable Coordinator", "email": "coordinator@college.edu", "role": "coordinator", "password": "coord1234"},
                     {"name": "Ms. Jithumol Thankachan", "email": "jt@college.edu", "role": "faculty", "password": "faculty1234", "faculty_id": fac_ids["AIML"][0]}):
            u.post("/users", headers=H, json=body)
        print(f"Inserted 5 departments, {len(rooms) + 10} rooms, {sum(len(v) for v in fac_ids.values())} faculty, 90 subjects, 15 classes.")
        if "--no-generate" not in args:
            print("Generating the timetable with the CP-SAT solver (about 30 seconds)...")
            sch.snapshot.__globals__["call"] = lambda svc, path, token=None, **k: a.get(path, headers=H)
            sch._snap["v"] = None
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
                        sub = next((f for f in fac_ids["AIML"] if str(f) not in busy), None)
                        if sub:
                            r = s.post("/substitutions", headers=H, json={"date": day.isoformat(), "class_id": int(cid), "period": pi + 1, "original_faculty_id": int(cell["f"][0]),
                                                                          "substitute_faculty_id": sub, "reason": "On duty leave", "status": "approved"})
                            made += r.status_code == 201
        print("Done. Sign in with admin@college.edu / admin123  (also: coordinator@college.edu / coord1234, jt@college.edu / faculty1234)")


if __name__ == "__main__":
    main()
