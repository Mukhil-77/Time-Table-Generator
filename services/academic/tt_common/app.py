"""Service factory: request ids, structured access log, error handling, health and readiness probes."""
import json
import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlmodel import Session

from . import settings
from .db import init_db



class JsonFormatter(logging.Formatter):
    def format(self, r):
        return json.dumps({"t": self.formatTime(r), "lvl": r.levelname, "logger": r.name, "msg": r.getMessage()})


_h = logging.StreamHandler()
_h.setFormatter(JsonFormatter())
logging.basicConfig(level=logging.INFO, handlers=[_h], force=True)
logging.getLogger("httpx").setLevel(logging.WARNING)


def create_service_app(name: str, title: str, engine, on_start=None) -> FastAPI:
    settings.check_production()
    log = logging.getLogger(name)
    app = FastAPI(title=title, version="1.0.0", docs_url="/docs", openapi_url="/openapi.json")

    @app.on_event("startup")
    def _start():
        init_db(engine)
        if on_start:
            on_start()

    @app.middleware("http")
    async def _mw(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        t0 = time.time()
        try:
            resp = await call_next(request)
        except Exception:  # last-resort handler: never leak internals
            log.exception("unhandled error on %s", request.url.path)
            resp = JSONResponse({"detail": "Internal server error", "request_id": rid}, status_code=500)
        resp.headers["x-request-id"] = rid
        if request.url.path not in ("/health", "/ready"):
            log.info("%s %s %s %dms rid=%s", request.method, request.url.path, resp.status_code, (time.time() - t0) * 1000, rid)
        return resp

    @app.get("/health", tags=["ops"])
    def health():
        return {"service": name, "status": "ok"}

    @app.get("/ready", tags=["ops"])
    def ready():
        try:
            with Session(engine) as s:
                s.exec(text("select 1"))
            return {"service": name, "ready": True}
        except Exception:
            return JSONResponse({"service": name, "ready": False}, status_code=503)

    return app
