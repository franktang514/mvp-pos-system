"""
Vercel Python Function entry — serves the FastAPI backend (backend/app) on the
same origin as the static frontend, so /api/* and /internal/* work in deployments.

Vercel's filesystem is read-only except /tmp, so the bundled seed SQLite DB is
copied there on cold start. Data written at runtime is per-instance and is lost
when the instance is recycled.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def _find_repo_root() -> Path:
    here = Path(__file__).resolve()
    for candidate in here.parents:
        if (candidate / "backend" / "app" / "main.py").is_file():
            return candidate
    raise RuntimeError(f"backend/app not found above {here}")


REPO_ROOT = _find_repo_root()
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _prepare_writable_db() -> Path | None:
    if not os.environ.get("VERCEL"):
        return None
    target = Path("/tmp/ai_coffee/ai_coffee.db")
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        seed = REPO_ROOT / "data" / "ai_coffee.db"
        if seed.is_file():
            shutil.copyfile(seed, target)
            seed_wal = seed.with_name(seed.name + "-wal")
            if seed_wal.is_file():
                shutil.copyfile(seed_wal, target.with_name(target.name + "-wal"))
    return target


_db_target = _prepare_writable_db()

from app.db.connection import set_db_path  # noqa: E402

if _db_target is not None:
    set_db_path(_db_target)

from app import database as db  # noqa: E402
from app.main import app  # noqa: E402

# Lifespan events are not guaranteed to run in serverless; both calls are idempotent.
db.init_db()
db.seed_sample_if_empty()

__all__ = ["app"]
