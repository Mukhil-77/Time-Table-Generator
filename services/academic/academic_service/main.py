"""academic-service: master data - departments, classes, subjects, faculty, rooms."""
import re
from typing import Optional

from fastapi import Depends, HTTPException
from sqlalchemy import JSON, Column, UniqueConstraint, func
from sqlmodel import Field, Session, SQLModel, select

from tt_common.app import create_service_app
from tt_common.crud import crud_router
from tt_common.db import make_engine, session_dep
from tt_common.security import Principal, current_user

engine = make_engine("academic")
get_session = session_dep(engine)
clean = lambda s: re.sub(r"[^A-Z0-9]", "", str(s).upper())  # noqa: E731


class DepartmentBase(SQLModel):
    code: str = Field(index=True, unique=True, min_length=1, max_length=12)
    name: str = Field(min_length=2, max_length=120)
    head: Optional[str] = None


class Department(DepartmentBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)


class RoomBase(SQLModel):
    name: str = Field(index=True, unique=True, min_length=1, max_length=40)
    type: str = "classroom"  # classroom | lab | hall
    capacity: int = Field(default=60, ge=1, le=2000)
    building: str = ""


class Room(RoomBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)


class ClassBase(SQLModel):
    dept_id: int = Field(foreign_key="department.id")
    year: int = Field(ge=1, le=6)
    section: str = Field(default="", max_length=3)
    strength: int = Field(default=60, ge=0, le=500)
    room_id: Optional[int] = Field(default=None, foreign_key="room.id")  # home classroom
    hall: str = ""
    mentor: str = ""
    semester_text: str = ""


class ClassGroup(ClassBase, table=True):
    __table_args__ = (UniqueConstraint("dept_id", "year", "section"),)
    id: Optional[int] = Field(default=None, primary_key=True)


class SubjectBase(SQLModel):
    code: str = Field(index=True, unique=True, min_length=2, max_length=20)
    name: str = Field(min_length=2, max_length=120)
    dept_id: int = Field(foreign_key="department.id")
    year: int = Field(ge=1, le=6)
    type: str = "T"  # T = theory, L = lab (two consecutive periods)
    category: str = "T"  # label printed in the PDF "Type" column: T, PEC, EEC, L ...
    hours: int = Field(default=3, ge=1, le=12)
    credits: int = Field(default=3, ge=0, le=20)
    joint: bool = False  # all listed faculty teach together
    faculty_ids: list[int] = Field(default_factory=list, sa_column=Column(JSON))


class Subject(SubjectBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)


class FacultyBase(SQLModel):
    abbr: str = Field(index=True, unique=True, min_length=1, max_length=8)
    name: str = Field(min_length=2, max_length=120)
    dept_id: Optional[int] = Field(default=None, foreign_key="department.id")
    email: str = ""
    max_day: int = Field(default=5, ge=1, le=12)
    max_week: int = Field(default=20, ge=1, le=60)
    active: bool = True


class Faculty(FacultyBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)


app = create_service_app("academic", "Timetable Platform - Academic Service", engine)


def p_dept(d, o, s):
    if "code" in d:
        d["code"] = clean(d["code"])
        if not d["code"]:
            raise HTTPException(422, "Department code must contain letters or digits")
    return d


def p_room(d, o, s):
    if "type" in d and d["type"] not in ("classroom", "lab", "hall"):
        raise HTTPException(422, "Room type must be classroom, lab or hall")
    return d


def p_class(d, o, s):
    if "section" in d:
        d["section"] = clean(d["section"])
    return d


def p_subject(d, o, s):
    t = d.get("type", o.type if o else "T")
    hours = d.get("hours", o.hours if o else 3)
    if t not in ("T", "L"):
        raise HTTPException(422, "Type must be T (theory) or L (lab)")
    if t == "L" and hours % 2:
        raise HTTPException(422, "A lab needs an even number of weekly periods (2, 4, ...)")
    if "code" in d:
        d["code"] = clean(d["code"])
    if "faculty_ids" in d:
        ids = list(dict.fromkeys(d["faculty_ids"]))
        found = {i for i in s.exec(select(Faculty.id).where(Faculty.id.in_(ids))).all()} if ids else set()
        if set(ids) - found:
            raise HTTPException(422, f"Unknown faculty id(s): {sorted(set(ids) - found)}")
        d["faculty_ids"] = ids
    return d


def p_faculty(d, o, s):
    if "abbr" in d:
        d["abbr"] = clean(d["abbr"])
        if not d["abbr"]:
            raise HTTPException(422, "Abbreviation must contain letters or digits")
    return d


def protect_dept(o, s):
    n = [(lbl, s.exec(select(func.count()).select_from(m).where(m.dept_id == o.id)).one()) for lbl, m in (("classes", ClassGroup), ("subjects", Subject), ("faculty", Faculty))]
    used = ", ".join(f"{c} {l}" for l, c in n if c)
    return f"Department is in use by {used}. Move or delete them first." if used else None


def protect_faculty(o, s):
    codes = [x.code for x in s.exec(select(Subject)).all() if o.id in (x.faculty_ids or [])]
    return f"{o.name} is an eligible teacher of {', '.join(codes[:5])}{'...' if len(codes) > 5 else ''}. Remove them from those subjects first." if codes else None


def cls_label(c, s=None):
    return f"class {c.year}-{c.section or '-'}"


R = dict(session_dep=get_session, service="academic")
app.include_router(crud_router(table=Department, base=DepartmentBase, prefix="/departments", tag="Department", search=("code", "name", "head"), default_sort="code", prepare=p_dept, protect=protect_dept, **R))
app.include_router(crud_router(table=Room, base=RoomBase, prefix="/rooms", tag="Room", search=("name", "building"), filters=("type",), default_sort="name", prepare=p_room, **R))
app.include_router(crud_router(table=ClassGroup, base=ClassBase, prefix="/classes", tag="Class", search=("section", "mentor", "hall"), filters=("dept_id", "year"), default_sort="year", prepare=p_class, label=cls_label, **R))
app.include_router(crud_router(table=Subject, base=SubjectBase, prefix="/subjects", tag="Subject", search=("code", "name"), filters=("dept_id", "year", "type", "category"), default_sort="code", prepare=p_subject, **R))
app.include_router(crud_router(table=Faculty, base=FacultyBase, prefix="/faculty", tag="Faculty", search=("abbr", "name", "email"), filters=("dept_id", "active"), default_sort="name", prepare=p_faculty, protect=protect_faculty, **R))


@app.get("/snapshot", tags=["master-data"])
def snapshot(_: Principal = Depends(current_user), s: Session = Depends(get_session)):
    """Every master-data list in one call - used by the other services and the UI."""
    g = lambda m, order: [o.model_dump() for o in s.exec(select(m).order_by(order)).all()]  # noqa: E731
    return {"departments": g(Department, Department.code), "rooms": g(Room, Room.name), "classes": g(ClassGroup, ClassGroup.id),
            "subjects": g(Subject, Subject.code), "faculty": g(Faculty, Faculty.name)}
