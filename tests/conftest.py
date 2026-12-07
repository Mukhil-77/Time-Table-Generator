import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="ttp-")
os.environ["AUDIT_DISABLED"] = "1"
for p in ["libs/common", "services/auth", "services/academic", "services/schedule", "services/report", "services/ai", "services/gateway"]:
    sys.path.insert(0, str(ROOT / p))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from tt_common.security import create_token  # noqa: E402


def hdr(role="admin", uid=1, dept=None, fid=None, tid=1):
    return {"Authorization": "Bearer " + create_token(uid, role, role.title(), dept, fid, tid)}


@pytest.fixture(scope="session")
def auth_client():
    from auth_service.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def acad_client():
    from academic_service.main import app
    with TestClient(app) as c:
        yield c


def make_snapshot():
    deps = [{"id": 1, "code": "AIML", "name": "AI and ML", "head": None}, {"id": 2, "code": "CSE", "name": "Computer Science", "head": None}]
    fac = [{"id": i, "abbr": a, "name": n, "dept_id": d, "email": "", "max_day": 5, "max_week": 20, "active": True} for i, a, n, d in
           [(1, "JT", "Ms. Jithumol", 1), (2, "GP", "Mr. Pandiya", 1), (3, "SN", "Mr. Nandhagopal", 1), (4, "KP", "Dr. Karthick", 1),
            (5, "AK", "Dr. Arun", 2), (6, "DS", "Ms. Divya", 2), (7, "PM", "Mr. Prakash", 2)]]
    subs = [dict(id=i, code=c, name=n, dept_id=d, year=y, type=t, category="L" if t == "L" else "T", hours=h, credits=3, joint=j, faculty_ids=f)
            for i, c, n, d, y, t, h, j, f in [
                (1, "AM401", "Deep Learning", 1, 4, "T", 4, False, [1, 2]), (2, "AM402", "Cloud Analytics", 1, 4, "T", 4, False, [2, 3]),
                (3, "AM403", "DL Laboratory", 1, 4, "L", 4, True, [1, 3]), (4, "AM404", "Object Detection", 1, 4, "T", 3, False, [3, 4]),
                (5, "CS301", "Compilers", 2, 3, "T", 4, False, [5, 6]), (6, "CS302", "Cloud Lab", 2, 3, "L", 2, False, [6, 7])]]
    rooms = [{"id": 1, "name": "Room 301", "type": "classroom", "capacity": 60, "building": ""}, {"id": 2, "name": "Room 302", "type": "classroom", "capacity": 60, "building": ""},
             {"id": 5, "name": "Room 303", "type": "classroom", "capacity": 60, "building": ""},
             {"id": 3, "name": "Lab 1", "type": "lab", "capacity": 40, "building": ""}, {"id": 4, "name": "Lab 2", "type": "lab", "capacity": 40, "building": ""}]
    classes = [{"id": 1, "dept_id": 1, "year": 4, "section": "A", "strength": 60, "room_id": 1, "hall": "", "mentor": "", "semester_text": ""},
               {"id": 2, "dept_id": 1, "year": 4, "section": "B", "strength": 60, "room_id": 2, "hall": "", "mentor": "", "semester_text": ""},
               {"id": 3, "dept_id": 2, "year": 3, "section": "A", "strength": 60, "room_id": None, "hall": "", "mentor": "", "semester_text": ""}]
    return {"departments": deps, "rooms": rooms, "classes": classes, "subjects": subs, "faculty": fac}


@pytest.fixture(scope="module")
def sched_client():
    import schedule_service.main as m
    real = m.snapshot
    m.snapshot = lambda token, tid=1: make_snapshot()
    try:
        with TestClient(m.app) as c:
            yield c
    finally:
        m.snapshot = real
