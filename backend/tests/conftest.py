"""Pytest fixtures — isolated temp SQLite DB per test session/function."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# Ensure backend/ is on path (same as ./be PYTHONPATH)
ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

# Disable DeepSeek + force ORCH auto for tests before app import
os.environ.setdefault("ORCH_AUTO_DISPATCH_ON_PAY", "true")
os.environ.setdefault("MW_MACHINE_ADAPTER", "mock")
os.environ.setdefault("MW_MOCK_DELAY_SEC", "0.01")
os.environ.setdefault("ORCH_ENABLE_AI_PRIORITIZER", "false")


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    """Redirect SoR to a temp file and initialize schema + seeds."""
    db_file = tmp_path / "test_ai_coffee.db"
    from app.db.connection import set_db_path
    from app import database as db
    from app.integration.dispatcher import reset_adapter

    set_db_path(db_file)
    reset_adapter()
    db.init_db()
    db.seed_sample_if_empty()
    yield db_file
    set_db_path(None)
    reset_adapter()


@pytest.fixture()
def client(temp_db):
    """FastAPI TestClient bound to isolated DB."""
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as c:
        yield c
