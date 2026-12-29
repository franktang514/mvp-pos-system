"""
Vercel Python Function entry — serves the FastAPI backend (backend/app) on the
same origin as the static frontend, so /api/* and /internal/* work in deployments.

The backend is installed into the function bundle as the `ai-coffee-backend`
package (see frontend/requirements.txt). Vercel's filesystem is read-only except
/tmp, so SQLite lives there and is seeded on cold start; data written at runtime
is per-instance and is lost when the instance is recycled.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_local_backend = Path(__file__).resolve().parents[2] / "backend"
if (_local_backend / "app" / "main.py").is_file() and str(_local_backend) not in sys.path:
    sys.path.insert(0, str(_local_backend))

from app.db.connection import set_db_path  # noqa: E402

if os.environ.get("VERCEL"):
    set_db_path(Path("/tmp/ai_coffee/ai_coffee.db"))

from app import database as db  # noqa: E402
from app.main import app  # noqa: E402

# Lifespan events are not guaranteed to run in serverless; both calls are idempotent.
db.init_db()
db.seed_sample_if_empty()

__all__ = ["app"]
