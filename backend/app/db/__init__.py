"""
Domain-oriented SoR access package.

- `app.db.connection` — WAL connections + health (always safe to import)
- `app.db.orders` / `products` / ... — domain facades re-exporting `app.database`

Import style (avoid circular imports — do not star-import domains here):

    from app.db.connection import get_conn, check_db_health
    from app.db import orders  # after app ready
    from app import database as db  # legacy monolith facade
"""

from __future__ import annotations

from app.db.connection import DB_PATH, check_db_health, get_conn, set_db_path

__all__ = [
    "DB_PATH",
    "get_conn",
    "set_db_path",
    "check_db_health",
]
