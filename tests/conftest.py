"""Shared pytest fixtures.

Spins up the API against a throwaway SQLite database (no external infra) and
loads the real store reference data (store_layout.json + pos_transactions.csv)
so tests exercise the genuine POS-correlation path.
"""
import os
import sys
import tempfile
import uuid

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))

# Point the app at a temp SQLite DB BEFORE importing it.
_DB_FD, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_DB_FD)
os.environ["DATABASE_URL"] = f"sqlite:///{_DB_PATH}"

import main  # noqa: E402
from db import EventRow, SessionLocal  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

main._startup()


@pytest.fixture(scope="session")
def client():
    return TestClient(main.app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _clean_events():
    """Truncate events before each test for isolation."""
    db = SessionLocal()
    db.query(EventRow).delete()
    db.commit()
    db.close()
    yield


def make_event(**overrides) -> dict:
    """Build a schema-valid event; override any field."""
    e = {
        "event_id": overrides.pop("event_id", str(uuid.uuid4())),
        "store_id": "ST1008",
        "camera_id": "CAM_FLOOR_01",
        "visitor_id": "VIS_test01",
        "event_type": "ENTRY",
        "timestamp": "2026-04-10T12:00:00Z",
        "zone_id": None,
        "dwell_ms": 0,
        "is_staff": False,
        "confidence": 0.9,
        "metadata": {"queue_depth": None, "sku_zone": None, "session_seq": 1},
    }
    e.update(overrides)
    return e


def teardown_module():  # pragma: no cover
    try:
        os.remove(_DB_PATH)
    except OSError:
        pass
