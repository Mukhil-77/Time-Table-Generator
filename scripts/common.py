"""Shared helpers for the launcher and seed scripts."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATHS = [ROOT / "libs" / "common"] + [ROOT / "services" / s for s in ("gateway", "auth", "academic", "schedule", "report", "ai")]


def load_env():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.split(" #")[0].strip().strip('"'))
    os.environ.setdefault("DATA_DIR", str(ROOT / "data"))


def add_paths():
    for p in PATHS:
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
