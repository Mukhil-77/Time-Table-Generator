import os

ENV = os.getenv("APP_ENV") or ("production" if os.getenv("VERCEL_ENV") == "production" else "development")
ON_VERCEL = bool(os.getenv("VERCEL"))


def _derive(label: str) -> str:
    """Zero-config deployments: when no secret is configured but a hosted database is, derive stable secrets from the database URL
    (itself a secret credential shared by all services). Set JWT_SECRET / SERVICE_TOKEN to use your own instead."""
    import hashlib
    import hmac
    base = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or ""
    return hmac.new(base.encode(), f"timetable-platform:{label}".encode(), hashlib.sha256).hexdigest() if base else ""


JWT_SECRET = os.getenv("JWT_SECRET") or _derive("jwt") or "dev-secret-change-me"
JWT_ALG = "HS256"
JWT_TTL_MIN = int(os.getenv("JWT_TTL_MIN", "480"))
SERVICE_TOKEN = os.getenv("SERVICE_TOKEN") or _derive("service") or "dev-service-token"  # service-to-service calls
URLS = {
    "auth": os.getenv("AUTH_URL", "http://127.0.0.1:8101"),
    "academic": os.getenv("ACADEMIC_URL", "http://127.0.0.1:8102"),
    "schedule": os.getenv("SCHEDULE_URL", "http://127.0.0.1:8103"),
    "report": os.getenv("REPORT_URL", "http://127.0.0.1:8104"),
    "ai": os.getenv("AI_URL", "http://127.0.0.1:8105"),
}


def check_production():
    """Refuse to boot in production with development secrets (a hosted database URL is enough: secrets are derived from it)."""
    if ENV == "production" and (JWT_SECRET == "dev-secret-change-me" or SERVICE_TOKEN == "dev-service-token"):
        raise RuntimeError("Production needs a hosted database (DATABASE_URL) or explicit JWT_SECRET and SERVICE_TOKEN values")


def database_configured() -> bool:
    return bool(os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or any(k.endswith("_DATABASE_URL") for k in os.environ))


def service_url(name: str, path: str = "") -> str:
    """Absolute URL of another service. On Vercel the base comes from the service binding (AUTH_URL, ACADEMIC_URL, ...), which
    may or may not end with a slash, so the join is done defensively."""
    return URLS[name].rstrip("/") + "/" + path.lstrip("/")
