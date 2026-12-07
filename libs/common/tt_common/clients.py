"""Service-to-service HTTP calls (forward the caller's token, else the service token) + audit events."""
import os
import threading
from typing import Any, Optional

import httpx
from fastapi import HTTPException

from . import settings


def _headers(token: Optional[str], tenant: Optional[int] = None):
    if token:
        return {"Authorization": token}
    return {"X-Service-Token": settings.SERVICE_TOKEN, **({"X-Tenant-Id": str(tenant)} if tenant else {})}


def call(service: str, path: str, token: Optional[str] = None, method: str = "GET", json: Any = None, params: Any = None, timeout: float = 20.0, tenant: Optional[int] = None):
    try:
        r = httpx.request(method, settings.service_url(service, path), headers=_headers(token, tenant), json=json, params=params, timeout=timeout)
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
            httpx.post(settings.service_url("auth", "/audit"), json={"user_id": user.id, "user_name": user.name, "service": service, "action": action, "tenant_id": getattr(user, "tenant_id", 0),
                       "entity": entity, "entity_id": None if entity_id is None else str(entity_id), "detail": detail[:500]},
                       headers={"X-Service-Token": settings.SERVICE_TOKEN}, timeout=2.0)
        except Exception:
            pass
    if settings.ON_VERCEL:  # a serverless instance is frozen once the response is sent, so a background thread would be lost
        run()
    else:
        threading.Thread(target=run, daemon=True).start()
