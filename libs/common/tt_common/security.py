import hashlib
import hmac
import os
import time
from dataclasses import dataclass
from typing import Optional

import jwt
from fastapi import Depends, Header, HTTPException

from . import settings

ROLES = ("admin", "coordinator", "faculty")


@dataclass
class Principal:
    id: int
    role: str
    name: str
    dept_id: Optional[int] = None
    faculty_id: Optional[int] = None
    tenant_id: int = 0          # the workspace (college) this user belongs to - every query is scoped by it
    service: bool = False
    raw: Optional[str] = None   # the caller's bearer header, forwarded on service-to-service calls


def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${h.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, salt, h = stored.split("$")
        calc = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1, dklen=32)
        return hmac.compare_digest(calc.hex(), h)
    except Exception:
        return False


def create_token(user_id: int, role: str, name: str, dept_id: Optional[int], faculty_id: Optional[int] = None, tenant_id: int = 1) -> str:
    now = int(time.time())
    return jwt.encode({"sub": str(user_id), "role": role, "name": name, "dept": dept_id, "fid": faculty_id, "tid": tenant_id, "iat": now,
                       "exp": now + settings.JWT_TTL_MIN * 60}, settings.JWT_SECRET, algorithm=settings.JWT_ALG)


def decode_token(token: str) -> Principal:
    try:
        p = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALG])
        if p.get("tid") is None:
            raise HTTPException(401, "Please sign in again")
        return Principal(int(p["sub"]), p["role"], p.get("name", ""), p.get("dept"), p.get("fid"), int(p["tid"]))
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Session expired - please sign in again")
    except Exception:
        raise HTTPException(401, "Invalid token")


def current_user(authorization: Optional[str] = Header(None), x_service_token: Optional[str] = Header(None), x_tenant_id: Optional[int] = Header(None)) -> Principal:
    """Every service verifies the caller itself (zero trust): a user JWT, or the shared service token."""
    if x_service_token is not None:
        if hmac.compare_digest(x_service_token, settings.SERVICE_TOKEN):
            return Principal(0, "admin", "service", tenant_id=x_tenant_id or 0, service=True)
        raise HTTPException(401, "Invalid service token")
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Sign in required")
    p = decode_token(authorization.split(" ", 1)[1])
    p.raw = authorization
    return p


def require(*roles: str):
    def dep(user: Principal = Depends(current_user)) -> Principal:
        if user.role not in roles:
            raise HTTPException(403, "You do not have permission to do this")
        return user
    return dep
