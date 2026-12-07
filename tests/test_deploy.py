"""Guards for the Vercel deployment: service config, bound URLs, vendored shared library, standalone imports, hosted DB URLs."""
import filecmp
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ("gateway", "auth", "academic", "schedule", "report", "ai")
MODULES = {"gateway": "gateway.main", "auth": "auth_service.main", "academic": "academic_service.main", "schedule": "schedule_service.main", "report": "report_service.main", "ai": "ai_service.main"}


def test_service_url_tolerates_trailing_slash():
    from tt_common import settings
    old = dict(settings.URLS)
    try:
        for base in ("https://auth.internal", "https://auth.internal/", "https://x.vercel.app/_svc/auth/"):
            settings.URLS["auth"] = base
            assert settings.service_url("auth", "/login") == base.rstrip("/") + "/login"
            assert settings.service_url("auth", "login") == base.rstrip("/") + "/login"
    finally:
        settings.URLS.update(old)


def test_vendored_common_copies_are_in_sync():
    src = ROOT / "libs" / "common" / "tt_common"
    for svc in SERVICES:
        dst = ROOT / "services" / svc / "tt_common"
        assert dst.exists(), f"{dst} missing - run: python scripts/sync_common.py"
        for f in src.glob("*.py"):
            assert filecmp.cmp(f, dst / f.name, shallow=False), f"{svc}/tt_common/{f.name} differs - run: python scripts/sync_common.py"


@pytest.mark.parametrize("svc", SERVICES)
def test_each_service_imports_from_its_own_folder_only(svc, tmp_path):
    """Vercel bundles one service folder: it must not depend on ../../libs/common or on a sibling service."""
    code = f"import {MODULES[svc]} as m; print(type(m.app).__name__)"
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env.update(DATA_DIR=str(tmp_path), PYTHONPATH=str(ROOT / "services" / svc))
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT / "services" / svc, env=env, capture_output=True, text=True)
    assert r.returncode == 0 and "FastAPI" in r.stdout, r.stderr[-400:]


def test_vercel_json_is_consistent_with_the_code():
    j = json.loads((ROOT / "vercel.json").read_text())
    from tt_common import settings
    envs = {f"{n.upper()}_URL": n for n in settings.URLS}
    assert not any(k in j for k in ("functions", "buildCommand", "installCommand", "framework", "outputDirectory"))  # not allowed at top level in services mode
    for name, s in j["services"].items():
        assert (ROOT / s["root"]).is_dir(), f"{name}: root {s['root']} missing"
        if s["framework"] == "fastapi":
            assert s["entrypoint"].split(":")[0] == MODULES[name] and (ROOT / s["root"] / s["entrypoint"].split(":")[0].replace(".", "/")).with_suffix(".py").exists()
            assert (ROOT / s["root"] / "requirements.txt").exists()
        for b in s.get("bindings", []):
            assert b["type"] == "service" and b["format"] == "url" and b["service"] in j["services"] and b["service"] != name
            assert envs[b["env"]] == b["service"], f"{name}: env {b['env']} must be the variable the code reads for {b['service']}"
    # every cross-service call in the code has a binding on the caller
    calls = {"gateway": {"auth", "academic", "schedule", "report", "ai"}, "academic": {"auth"}, "schedule": {"academic", "auth"}, "report": {"academic", "schedule"}}
    for caller, targets in calls.items():
        assert {b["service"] for b in j["services"][caller].get("bindings", [])} >= targets, caller
    dests = [r["destination"]["service"] for r in j["rewrites"]]
    assert dests == ["gateway", "frontend"] and j["rewrites"][-1]["source"] == "/(.*)"  # most specific first, catch-all last
    assert set(dests) == {"gateway", "frontend"}  # everything else stays internal


def test_hosted_database_urls(monkeypatch, tmp_path):
    pytest.importorskip("psycopg")
    from tt_common.db import make_engine
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pw@db.example.com/neondb?sslmode=require")
    e = make_engine("auth")
    assert e.url.drivername == "postgresql+psycopg" and e.url.database == "neondb" and e.url.query.get("sslmode") == "require"
    monkeypatch.setenv("AUTH_DATABASE_URL", "sqlite:///" + str(tmp_path / "a.db"))
    assert make_engine("auth").url.drivername == "sqlite"  # a per-service URL wins over the shared one


def test_vercel_defaults_use_tmp_and_production(monkeypatch):
    import importlib
    from tt_common import settings
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.delenv("APP_ENV", raising=False)
    s = importlib.reload(settings)
    try:
        assert s.ENV == "production" and s.ON_VERCEL
        with pytest.raises(RuntimeError):
            s.check_production()  # default dev secrets are refused on a production deployment
    finally:
        monkeypatch.undo()
        importlib.reload(settings)


def test_zero_config_secrets_are_derived_from_the_database_url(monkeypatch):
    import importlib
    from tt_common import settings
    try:
        monkeypatch.delenv("JWT_SECRET", raising=False)
        monkeypatch.delenv("SERVICE_TOKEN", raising=False)
        monkeypatch.setenv("VERCEL_ENV", "production")
        monkeypatch.setenv("DATABASE_URL", "postgres://u:secret-one@host/db")
        a = importlib.reload(settings)
        first = (a.JWT_SECRET, a.SERVICE_TOKEN)
        a.check_production()  # a hosted database is enough for production
        assert first[0] != first[1] and len(first[0]) == 64 and "dev-" not in first[0]
        assert (importlib.reload(settings).JWT_SECRET, settings.SERVICE_TOKEN) == first  # stable across instances / restarts
        monkeypatch.setenv("DATABASE_URL", "postgres://u:another@host/db")
        assert importlib.reload(settings).JWT_SECRET != first[0]  # different database -> different secrets
        monkeypatch.setenv("JWT_SECRET", "my-own-secret-value")
        assert importlib.reload(settings).JWT_SECRET == "my-own-secret-value"  # explicit values always win
    finally:
        monkeypatch.undo()
        importlib.reload(settings)
