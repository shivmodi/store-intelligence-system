# PROMPT: "Write pytest tests for GET /health (reports DB up + per-store last
#   event + STALE_FEED) and for graceful degradation: when the database raises,
#   analytics endpoints must return HTTP 503 with a structured body and no raw
#   stack trace."
# CHANGES MADE: Simulated the DB outage by overriding the get_db dependency with
#   a session whose .query raises OperationalError, which exercises the real
#   exception handler path instead of mocking the response.
import uuid

import pytest
from sqlalchemy.exc import OperationalError

import main
from conftest import make_event
from db import get_db


def test_health_reports_db_and_feeds(client):
    # seed one event so the store has a last_event timestamp
    client.post("/events/ingest", json={"events": [make_event(event_id=str(uuid.uuid4()))]})
    body = client.get("/health").json()
    assert body["database"] is True
    assert body["status"] in {"ok", "degraded"}
    feeds = {f["store_id"]: f for f in body["feeds"]}
    assert "ST1008" in feeds


def test_stale_feed_warning_present(client):
    # The bundled data is historical (April), so the live feed is stale now.
    client.post("/events/ingest", json={"events": [make_event(event_id=str(uuid.uuid4()))]})
    body = client.get("/health").json()
    assert any("STALE_FEED" in w for w in body["warnings"])


class _BrokenSession:
    def query(self, *a, **k):
        raise OperationalError("SELECT 1", {}, Exception("db down"))

    def close(self):
        pass


def test_db_unavailable_returns_503(client):
    def _broken_db():
        yield _BrokenSession()

    main.app.dependency_overrides[get_db] = _broken_db
    try:
        resp = client.get("/stores/ST1008/metrics")
        assert resp.status_code == 503
        body = resp.json()
        assert body["error"] == "database_unavailable"
        assert "trace_id" in body
        assert "Traceback" not in resp.text   # no raw stack trace leaked
    finally:
        main.app.dependency_overrides.pop(get_db, None)
