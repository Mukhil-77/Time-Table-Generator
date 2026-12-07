import os
from pathlib import Path

from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine


def make_engine(name: str):
    """One database per service. SQLite by default (./data/<name>.db); set <NAME>_DATABASE_URL for PostgreSQL."""
    # per-service URL  ->  shared DATABASE_URL / POSTGRES_URL (Vercel + Neon/Supabase)  ->  local SQLite file
    url = os.getenv(f"{name.upper()}_DATABASE_URL") or os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")
    if url:
        for old in ("postgres://", "postgresql://"):  # SQLAlchemy needs the driver name; we ship psycopg 3
            if url.startswith(old):
                url = "postgresql+psycopg://" + url[len(old):]
    else:
        # the Vercel file system is read-only apart from /tmp (ephemeral): fine for stateless services, not for real data
        data_dir = os.getenv("DATA_DIR") or ("/tmp/timetable-data" if os.getenv("VERCEL") else "data")
        Path(data_dir).mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{data_dir}/{name}.db"
    # hosted Postgres behind a pooler (Neon / PgBouncer): small per-instance pools, no server-side prepared statements, recycle idle connections
    kw = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {
        "pool_pre_ping": True, "pool_size": 2, "max_overflow": 3, "pool_recycle": 300, "connect_args": {"prepare_threshold": None}}
    engine = create_engine(url, **kw)
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _fk(dbapi, _):  # enforce foreign keys so "in use" deletes are refused
            dbapi.execute("PRAGMA foreign_keys=ON")
    return engine


def session_dep(engine):
    def dep():
        with Session(engine) as s:
            yield s
    return dep


def init_db(engine):
    """Create tables. Several cold-started instances may race on first deploy, so tolerate "already exists" once."""
    import time
    for attempt in (1, 2, 3):
        try:
            SQLModel.metadata.create_all(engine)
            return
        except Exception:
            if attempt == 3:
                raise
            time.sleep(0.4 * attempt)
