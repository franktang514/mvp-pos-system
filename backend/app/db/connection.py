"""
SQLite connection layer — WAL, foreign keys, busy timeout, health check.
All SoR modules should obtain connections via get_conn().
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Any

logger = logging.getLogger("ai_coffee.db")

# backend/app/db/connection.py → repo root / data
DB_PATH = Path(__file__).resolve().parent.parent.parent.parent / "data" / "ai_coffee.db"

# Allow override in tests via set_db_path()
_db_path_override: Path | None = None


def set_db_path(path: Path | str | None) -> None:
    """Test helper: redirect DB file (None restores default)."""
    global _db_path_override
    _db_path_override = Path(path) if path is not None else None


def get_db_path() -> Path:
    return _db_path_override or DB_PATH


def get_conn() -> sqlite3.Connection:
    """
    Open a SQLite connection with production-leaning pragmas.

    - WAL: better concurrent read during writes (demo multi-tab safe-ish)
    - foreign_keys ON
    - busy_timeout: wait instead of immediate locked errors
    """
    path = get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA temp_store = MEMORY")
    except sqlite3.Error as e:
        logger.warning("pragma setup failed: %s", e)
    return conn


def check_db_health() -> dict[str, Any]:
    """
    Lightweight SoR probe for /api/health.
    Returns ok flag, path, journal mode, and optional error.
    """
    path = get_db_path()
    result: dict[str, Any] = {
        "ok": False,
        "path": str(path),
        "exists": path.exists(),
        "journal_mode": None,
        "error": None,
    }
    try:
        with get_conn() as conn:
            row = conn.execute("PRAGMA journal_mode").fetchone()
            result["journal_mode"] = (row[0] if row else None)
            conn.execute("SELECT 1").fetchone()
            # smoke: products table should exist after init_db
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            result["tables_count"] = len(tables)
            result["has_products"] = "products" in tables
            result["ok"] = True
    except Exception as e:
        result["error"] = str(e)
        logger.exception("db health check failed")
    return result
