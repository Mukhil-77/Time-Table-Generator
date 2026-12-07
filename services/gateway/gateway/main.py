"""API gateway: single entry point. Authenticates every call, rate-limits, adds security headers, proxies /api/<service>/...
to the right microservice and serves the built web app."""
import asyncio
import os
import time
from collections import defaultdict, deque
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from tt_common import settings
from tt_common.security import decode_token

ROOT = Path(__file__).resolve().parents[3]
DIST = Path(os.getenv("FRONTEND_DIST", ROOT / "frontend" / "dist"))
settings.check_production()
app = FastAPI(title="Timetable Platform - API Gateway", version="1.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
_client: httpx.AsyncClient | None = None
_hits: dict[str, deque] = defaultdict(deque)
PASS_REQ = {"authorization", "content-type", "accept", "x-request-id"}
PASS_RESP = {"content-type", "content-disposition", "x-request-id"}
CSP = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; font-src 'self' data:; frame-ancestors 'none'"


def get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=150, limits=httpx.Limits(max_connections=200, max_keepalive_connections=40))
    return _client


def limited(key: str, limit: int, window: int = 60) -> bool:
    now, q = time.time(), _hits[key]
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= limit:
        return True
    q.append(now)
    return False


@app.middleware("http")
async def secure(request: Request, call_next):
    ip = request.client.host if request.client else "?"
    if request.url.path.startswith("/api/") and limited(f"all:{ip}", int(os.getenv("RATE_LIMIT_PER_MIN", "1200"))):
        return JSONResponse({"detail": "Too many requests - slow down"}, status_code=429)
    resp = await call_next(request)
    resp.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "same-origin",
                         "Content-Security-Policy": CSP, "Permissions-Policy": "geolocation=(), microphone=(), camera=()"})
    return resp


@app.get("/api/health", tags=["ops"])
async def health():
    async def ping(name, url):
        try:
            r = await get_client().get(settings.service_url(name, "/health"), timeout=3)
            return name, r.status_code == 200
        except Exception:
            return name, False
    res = dict(await asyncio.gather(*[ping(n, u) for n, u in settings.URLS.items()]))
    # on Vercel the services need a hosted database; tell the sign-in page when it has not been connected yet
    setup_needed = settings.ON_VERCEL and not settings.database_configured()
    return JSONResponse({"gateway": "ok", "services": res, "healthy": all(res.values()), "setup_needed": setup_needed,
                         "setup_hint": "Database not connected: in Vercel open Storage, add Neon Postgres and redeploy." if setup_needed else ""},
                        status_code=200 if all(res.values()) else 503)


@app.api_route("/api/{service}/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], tags=["proxy"])
async def proxy(service: str, path: str, request: Request):
    if service not in settings.URLS:
        raise HTTPException(404, "Unknown service")
    public = service == "auth" and path in ("login", "signup")
    if public:
        ip = request.client.host if request.client else "?"
        if limited(f"{path}:{ip}", 20 if path == "login" else 10):
            raise HTTPException(429, "Too many attempts - wait a minute and try again")
    else:
        auth = request.headers.get("authorization", "")
        if not auth.lower().startswith("bearer "):
            raise HTTPException(401, "Sign in required")
        decode_token(auth.split(" ", 1)[1])
    if service == "auth" and path.startswith("audit") and request.method != "GET":
        raise HTTPException(403, "Internal endpoint")
    headers = {k: v for k, v in request.headers.items() if k.lower() in PASS_REQ}  # never forward client-supplied service tokens
    try:
        r = await get_client().request(request.method, settings.service_url(service, path), params=request.query_params, content=await request.body(), headers=headers)
    except httpx.HTTPError:
        raise HTTPException(503, f"{service} service is unavailable")
    return Response(r.content, status_code=r.status_code, headers={k: v for k, v in r.headers.items() if k.lower() in PASS_RESP})


@app.get("/{full_path:path}", include_in_schema=False)
async def spa(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(404, "Not found")
    f = (DIST / full_path).resolve()
    if full_path and f.is_file() and DIST.resolve() in f.parents:
        return FileResponse(f, headers={"Cache-Control": "public, max-age=31536000, immutable"} if "assets/" in full_path else {})
    idx = DIST / "index.html"
    if idx.exists():
        return FileResponse(idx, headers={"Cache-Control": "no-cache"})
    return JSONResponse({"detail": "Frontend not built yet - run: cd frontend && npm run build"}, status_code=404)
