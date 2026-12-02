import os
from pathlib import Path

from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine


def make_engine(name: str):
    """One database per service. SQLite by default (./data/<name>.db); set <NAME>_DATABASE_URL for PostgreSQL."""
    url = os.getenv(f"{name.upper()}_DATABASE_URL")
    if not url:
        Path(os.getenv("DATA_DIR", "data")).mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{os.getenv('DATA_DIR', 'data')}/{name}.db"
    kw = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {"pool_pre_ping": True}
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
    SQLModel.metadata.create_all(engine)
