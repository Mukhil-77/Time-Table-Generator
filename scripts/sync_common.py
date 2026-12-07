"""Vercel builds every service from its own folder, so a service cannot import ../../libs/common.
libs/common/tt_common stays the single source of truth; this script copies it into each service folder.
Run it after editing libs/common (tests/test_vendored_common.py fails if the copies drift)."""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "libs" / "common" / "tt_common"
for svc in ("gateway", "auth", "academic", "schedule", "report", "ai"):
    dst = ROOT / "services" / svc / "tt_common"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(SRC, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    print("synced", dst.relative_to(ROOT))
