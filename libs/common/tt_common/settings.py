import os

ENV = os.getenv("APP_ENV", "development")
JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-me")
JWT_ALG = "HS256"
JWT_TTL_MIN = int(os.getenv("JWT_TTL_MIN", "480"))
SERVICE_TOKEN = os.getenv("SERVICE_TOKEN", "dev-service-token")  # service-to-service calls
URLS = {
    "auth": os.getenv("AUTH_URL", "http://127.0.0.1:8101"),
    "academic": os.getenv("ACADEMIC_URL", "http://127.0.0.1:8102"),
    "schedule": os.getenv("SCHEDULE_URL", "http://127.0.0.1:8103"),
    "report": os.getenv("REPORT_URL", "http://127.0.0.1:8104"),
    "ai": os.getenv("AI_URL", "http://127.0.0.1:8105"),
}


def check_production():
    """Refuse to boot in production with development secrets."""
    if ENV == "production" and ("dev-" in JWT_SECRET or "dev-" in SERVICE_TOKEN):
        raise RuntimeError("APP_ENV=production requires JWT_SECRET and SERVICE_TOKEN to be set to strong random values")
