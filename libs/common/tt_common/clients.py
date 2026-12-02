"""Service-to-service HTTP calls (forward the caller's token, else the service token) + audit events."""
import os
import threading
from typing import Any, Optional

import httpx
from fastapi import HTTPException

from . import settings


def _headers(token: Optional[str]):
    return {"Authorization": token} if token else {"X-Service-Token": settings.SERVICE_TOKEN}


def call(service: str, path: str, token: Optional[str] = None, method: str = "GET", json: Any = None, params: Any = None, timeout: float = 20.0):
    try:
        r = httpx.request(method, settings.URLS[service] + path, headers=_headers(token), json=json, params=params, timeout=timeout)
    except httpx.HTTPError as e:
        raise HTTPException(503, f"{service} service unavailable ({type(e).__name__})")
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except Exception:
            detail = r.text
        raise HTTPException(r.status_code, detail)
    return r


def audit(user, service: str, action: str, entity: str, entity_id: Any = None, detail: str = ""):
    """Fire-and-forget audit event; never blocks or fails the request."""
    if os.getenv("AUDIT_DISABLED"):
        return
    def run():
        try:
            httpx.post(settings.URLS["auth"] + "/audit", json={"user_id": user.id, "user_name": user.name, "service": service, "action": action,
                       "entity": entity, "entity_id": None if entity_id is None else str(entity_id), "detail": detail[:500]},
                       headers={"X-Service-Token": settings.SERVICE_TOKEN}, timeout=2.0)
        except Exception:
            pass
    threading.Thread(target=run, daemon=True).start()
