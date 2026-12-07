"""auth-service: workspaces (tenants), sign-up / sign-in (JWT), roles and the per-workspace audit log.

Every college that signs up gets its own workspace; its users, data and audit trail are invisible to every other workspace."""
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
now = lambda: datetime.now(timezone.utc)  # noqa: E731


class Tenant(SQLModel, table=True):
    """A workspace = one college. All academic data and timetables belong to exactly one tenant."""
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(max_length=120)
    created_at: datetime = Field(default_factory=now)


class UserBase(SQLModel):
    name: str = Field(min_length=2, max_length=80)
    email: str = Field(index=True, max_length=120)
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
    tenant_id: int = Field(foreign_key="tenant.id", index=True)
    name: str
    email: str = Field(index=True, unique=True)  # one account per e-mail address, platform-wide
    role: str = "faculty"
    dept_id: Optional[int] = None
    faculty_id: Optional[int] = None
    active: bool = True
    password_hash: str = ""
    created_at: datetime = Field(default_factory=now)


class AuditLog(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: int = Field(default=0, index=True)
    ts: datetime = Field(default_factory=now, index=True)
    user_id: int = 0
    user_name: str = ""
    service: str = ""
    action: str = ""
    entity: str = ""
    entity_id: Optional[str] = None
    detail: str = ""


def seed_admin():
    """Local/dev convenience: a demo workspace with a ready admin. In production the first person simply signs up
    (an admin is only seeded there when ADMIN_PASSWORD is set explicitly)."""
    with Session(engine) as s:
        if s.exec(select(func.count()).select_from(User)).one() == 0:
            pw = os.getenv("ADMIN_PASSWORD") or ("admin123" if settings.ENV != "production" else "")
            if not pw:
                return
            t = Tenant(name=os.getenv("ADMIN_WORKSPACE", "Demo College"))
            s.add(t)
            s.commit()
            s.refresh(t)
            s.add(User(tenant_id=t.id, name="Administrator", email=os.getenv("ADMIN_EMAIL", "admin@college.edu"), role="admin", password_hash=hash_password(pw)))
            s.commit()


app = create_service_app("auth", "Timetable Platform - Auth Service", engine, on_start=seed_admin)


def user_out(u: User, tenant: Optional[Tenant] = None) -> dict:
    d = u.model_dump(exclude={"password_hash"})
    if tenant is not None:
        d["tenant_name"] = tenant.name
    return d


def prepare_user(data: dict, obj, s: Session, u: Principal) -> dict:
    pw = data.pop("password", None)
    if pw:
        if len(pw) < 8:
            raise HTTPException(422, "Password must be at least 8 characters")
        data["password_hash"] = hash_password(pw)
    elif obj is None:
        raise HTTPException(422, "A password is required for a new user")
    if obj is not None and obj.id == u.id and (data.get("role", obj.role) != "admin" or data.get("active", obj.active) is False):
        raise HTTPException(409, "You cannot remove your own administrator access")
    return data


def protect_user(o: User, s: Session):
    if o.role == "admin" and s.exec(select(func.count()).select_from(User).where(User.tenant_id == o.tenant_id, User.role == "admin", User.active == True)).one() <= 1:  # noqa: E712
        return "You cannot delete the last administrator of this workspace"


app.include_router(crud_router(table=User, base=UserBase, prefix="/users", tag="User", service="auth", session_dep=get_session,
                               read=("admin",), write=("admin",), search=("name", "email"), filters=("role", "active", "dept_id"),
                               default_sort="name", prepare=prepare_user, out=user_out, protect=protect_user, label=lambda u: u.email))

_attempts: dict[str, deque] = defaultdict(deque)


class Login(BaseModel):
    email: str
    password: str


class Signup(BaseModel):
    organization: str = Field(min_length=2, max_length=120)
    name: str = Field(min_length=2, max_length=80)
    email: str
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        v = v.strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v):
            raise ValueError("Enter a valid e-mail address")
        return v


class ChangePw(BaseModel):
    current_password: str
    new_password: str


def session_payload(u: User, t: Tenant) -> dict:
    return {"access_token": create_token(u.id, u.role, u.name, u.dept_id, u.faculty_id, u.tenant_id), "token_type": "bearer", "user": user_out(u, t)}


@app.post("/signup", status_code=201, tags=["auth"])
def signup(body: Signup, s: Session = Depends(get_session)):
    """Create a NEW workspace (college) and its first administrator. Existing e-mail addresses must sign in instead."""
    if s.exec(select(User).where(User.email == body.email)).first():
        raise HTTPException(409, "An account with this e-mail already exists - please sign in instead")
    t = Tenant(name=body.organization.strip())
    s.add(t)
    s.commit()
    s.refresh(t)
    u = User(tenant_id=t.id, name=body.name.strip(), email=body.email, role="admin", password_hash=hash_password(body.password))
    s.add(u)
    try:
        s.commit()
    except Exception:
        s.rollback()
        s.delete(t)
        s.commit()
        raise HTTPException(409, "An account with this e-mail already exists - please sign in instead")
    s.refresh(u)
    return session_payload(u, t)


@app.post("/login", tags=["auth"])
def login(body: Login, s: Session = Depends(get_session)):
    key, ts = body.email.strip().lower(), time.time()
    q = _attempts[key]
    while q and ts - q[0] > 300:
        q.popleft()
    if len(q) >= 5:
        raise HTTPException(429, "Too many failed attempts - try again in a few minutes")
    u = s.exec(select(User).where(User.email == key)).first()
    if not u or not u.active or not verify_password(body.password, u.password_hash):
        q.append(ts)
        raise HTTPException(401, "Incorrect e-mail or password")
    q.clear()
    return session_payload(u, s.get(Tenant, u.tenant_id))


@app.get("/me", tags=["auth"])
def me(p: Principal = Depends(current_user), s: Session = Depends(get_session)):
    u = s.get(User, p.id)
    if not u or not u.active or u.tenant_id != p.tenant_id:
        raise HTTPException(401, "Account disabled")
    return user_out(u, s.get(Tenant, u.tenant_id))


class TenantPatch(BaseModel):
    name: str = Field(min_length=2, max_length=120)


@app.patch("/tenant", tags=["auth"])
def rename_workspace(body: TenantPatch, p: Principal = Depends(require("admin")), s: Session = Depends(get_session)):
    t = s.get(Tenant, p.tenant_id)
    t.name = body.name.strip()
    s.add(t)
    s.commit()
    return {"id": t.id, "name": t.name}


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
    tenant_id: int = 0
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
               u: Principal = Depends(require("admin")), s: Session = Depends(get_session)):
    stmt = select(AuditLog).where(AuditLog.tenant_id == u.tenant_id)
    if q:
        stmt = stmt.where(or_(*[cast(getattr(AuditLog, c), String).ilike(f"%{q}%") for c in ("user_name", "detail", "entity")]))
    for col, v in (("service", service), ("action", action), ("entity", entity)):
        if v:
            stmt = stmt.where(getattr(AuditLog, col) == v)
    total = s.exec(select(func.count()).select_from(stmt.subquery())).one()
    rows = s.exec(stmt.order_by(AuditLog.id.desc()).offset((page - 1) * size).limit(size)).all()
    return {"items": [r.model_dump(exclude={"tenant_id"}) for r in rows], "total": total, "page": page, "size": size}
