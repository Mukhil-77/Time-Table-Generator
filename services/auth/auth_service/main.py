"""auth-service: identity (users, roles, JWT login) and the platform audit log."""
import os
import re
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, field_validator
from sqlalchemy import String, cast, func, or_
from sqlmodel import Field, Session, SQLModel, select

from tt_common import settings
from tt_common.app import create_service_app
from tt_common.crud import crud_router
from tt_common.db import make_engine, session_dep
from tt_common.security import ROLES, Principal, create_token, current_user, hash_password, require, verify_password

engine = make_engine("auth")
get_session = session_dep(engine)


class UserBase(SQLModel):
    name: str = Field(min_length=2, max_length=80)
    email: str = Field(index=True, unique=True, max_length=120)
    role: str = "faculty"
    dept_id: Optional[int] = None
    faculty_id: Optional[int] = None
    active: bool = True
    password: Optional[str] = None  # write-only

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        v = v.strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v):
            raise ValueError("Enter a valid e-mail address")
        return v

    @field_validator("role")
    @classmethod
    def _role(cls, v):
        if v not in ROLES:
            raise ValueError(f"Role must be one of {', '.join(ROLES)}")
        return v


class User(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    email: str = Field(index=True, unique=True)
    role: str = "faculty"
    dept_id: Optional[int] = None
    faculty_id: Optional[int] = None
    active: bool = True
    password_hash: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AuditLog(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    ts: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
    user_id: int = 0
    user_name: str = ""
    service: str = ""
    action: str = ""
    entity: str = ""
    entity_id: Optional[str] = None
    detail: str = ""


def seed_admin():
    with Session(engine) as s:
        if s.exec(select(func.count()).select_from(User)).one() == 0:
            email, pw = os.getenv("ADMIN_EMAIL", "admin@college.edu"), os.getenv("ADMIN_PASSWORD", "admin123")
            if settings.ENV == "production" and pw == "admin123":
                raise RuntimeError("Set ADMIN_PASSWORD before first start in production")
            s.add(User(name="Administrator", email=email, role="admin", password_hash=hash_password(pw)))
            s.commit()


app = create_service_app("auth", "Timetable Platform - Auth Service", engine, on_start=seed_admin)


def user_out(u: User) -> dict:
    d = u.model_dump()
    d.pop("password_hash", None)
    return d


def prepare_user(data: dict, obj, s: Session) -> dict:
    pw = data.pop("password", None)
    if pw:
        if len(pw) < 8:
            raise HTTPException(422, "Password must be at least 8 characters")
        data["password_hash"] = hash_password(pw)
    elif obj is None:
        raise HTTPException(422, "A password is required for a new user")
    return data


def protect_user(u: User, s: Session):
    if u.role == "admin" and s.exec(select(func.count()).select_from(User).where(User.role == "admin", User.active == True)).one() <= 1:  # noqa: E712
        return "You cannot delete the last administrator"


app.include_router(crud_router(table=User, base=UserBase, prefix="/users", tag="User", service="auth", session_dep=get_session,
                               read=("admin",), write=("admin",), search=("name", "email"), filters=("role", "active", "dept_id"),
                               default_sort="name", prepare=prepare_user, out=user_out, protect=protect_user, label=lambda u: u.email))

_attempts: dict[str, deque] = defaultdict(deque)


class Login(BaseModel):
    email: str
    password: str


class ChangePw(BaseModel):
    current_password: str
    new_password: str


@app.post("/login", tags=["auth"])
def login(body: Login, s: Session = Depends(get_session)):
    key, now = body.email.strip().lower(), time.time()
    q = _attempts[key]
    while q and now - q[0] > 300:
        q.popleft()
    if len(q) >= 5:
        raise HTTPException(429, "Too many failed attempts - try again in a few minutes")
    u = s.exec(select(User).where(User.email == key)).first()
    if not u or not u.active or not verify_password(body.password, u.password_hash):
        q.append(now)
        raise HTTPException(401, "Incorrect e-mail or password")
    q.clear()
    return {"access_token": create_token(u.id, u.role, u.name, u.dept_id, u.faculty_id), "token_type": "bearer", "user": user_out(u)}


@app.get("/me", tags=["auth"])
def me(p: Principal = Depends(current_user), s: Session = Depends(get_session)):
    u = s.get(User, p.id)
    if not u or not u.active:
        raise HTTPException(401, "Account disabled")
    return user_out(u)


@app.post("/change-password", tags=["auth"])
def change_password(body: ChangePw, p: Principal = Depends(current_user), s: Session = Depends(get_session)):
    u = s.get(User, p.id)
    if not u or not verify_password(body.current_password, u.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    if len(body.new_password) < 8:
        raise HTTPException(422, "Password must be at least 8 characters")
    u.password_hash = hash_password(body.new_password)
    s.add(u)
    s.commit()
    return {"changed": True}


class AuditIn(BaseModel):
    user_id: int = 0
    user_name: str = ""
    service: str
    action: str
    entity: str
    entity_id: Optional[str] = None
    detail: str = ""


@app.post("/audit", status_code=201, tags=["audit"])
def add_audit(body: AuditIn, p: Principal = Depends(current_user), s: Session = Depends(get_session)):
    if not p.service:
        raise HTTPException(403, "Only services may write audit events")
    s.add(AuditLog(**body.model_dump()))
    s.commit()
    return {"ok": True}


@app.get("/audit", tags=["audit"])
def list_audit(q: str = "", service: str = "", action: str = "", entity: str = "", page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=500),
               _: Principal = Depends(require("admin")), s: Session = Depends(get_session)):
    stmt = select(AuditLog)
    if q:
        stmt = stmt.where(or_(*[cast(getattr(AuditLog, c), String).ilike(f"%{q}%") for c in ("user_name", "detail", "entity")]))
    for col, v in (("service", service), ("action", action), ("entity", entity)):
        if v:
            stmt = stmt.where(getattr(AuditLog, col) == v)
    total = s.exec(select(func.count()).select_from(stmt.subquery())).one()
    rows = s.exec(stmt.order_by(AuditLog.id.desc()).offset((page - 1) * size).limit(size)).all()
    return {"items": [r.model_dump() for r in rows], "total": total, "page": page, "size": size}
