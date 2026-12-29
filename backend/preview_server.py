"""
Single-origin preview server: the FastAPI API plus the static frontend on one port,
mirroring the Vercel deployment layout (frontend/vercel.json).

    cd frontend && uv run --with uvicorn uvicorn preview_server:app --app-dir ../backend --port 3000

Uses a scratch copy of data/ai_coffee.db so previews don't modify the committed DB.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from fastapi.staticfiles import StaticFiles

from app.db.connection import DB_PATH, set_db_path

_scratch_db = Path(tempfile.gettempdir()) / "ai_coffee_preview" / "ai_coffee.db"
if not _scratch_db.exists():
    _scratch_db.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal"):
        src = DB_PATH.with_name(DB_PATH.name + suffix)
        if src.is_file():
            shutil.copyfile(src, _scratch_db.with_name(_scratch_db.name + suffix))
set_db_path(_scratch_db)

from app.main import app  # noqa: E402

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
