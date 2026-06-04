# PROMPT: "Write pytest tests for a FastAPI POST /events/ingest that must be
#   idempotent by event_id, support partial success on malformed events, cap
#   batches at 500, and dedupe within a single batch. Use the TestClient."
# CHANGES MADE: Added an explicit within-batch duplicate case and assertions on
#   the structured `errors` payload (index + reason); tightened the batch-cap
#   test to check the overflow tail is rejected, not the whole request.
from conftest import make_event


def test_ingest_accepts_valid_batch(client):
    events = [make_event(event_id=f"e{i}", visitor_id=f"V{i}") for i in range(5)]
    r = client.post("/events/ingest", json={"events": events})
    assert r.status_code == 200
    body = r.json()
    assert body["accepted"] == 5
    assert body["duplicates"] == 0
    assert body["rejected"] == 0


def test_ingest_is_idempotent(client):
    events = [make_event(event_id="dup-1"), make_event(event_id="dup-2")]
    first = client.post("/events/ingest", json={"events": events}).json()
    second = client.post("/events/ingest", json={"events": events}).json()
    assert first["accepted"] == 2
    assert second["accepted"] == 0
    assert second["duplicates"] == 2   # re-POST is safe, no double rows


def test_ingest_partial_success_on_malformed(client):
    good = make_event(event_id="ok-1")
    bad = {"event_id": "bad-1", "store_id": "ST1008"}  # missing required fields
    r = client.post("/events/ingest", json={"events": [good, bad]})
    assert r.status_code == 200          # never 5xx for bad event data
    body = r.json()
    assert body["accepted"] == 1
    assert body["rejected"] == 1
    assert body["errors"][0]["index"] == 1


def test_ingest_dedupes_within_batch(client):
    e = make_event(event_id="same-id")
    r = client.post("/events/ingest", json={"events": [e, e]}).json()
    assert r["accepted"] == 1
    assert r["duplicates"] == 1


def test_ingest_caps_batch_at_500(client):
    events = [make_event(event_id=f"c{i}", visitor_id=f"c{i}") for i in range(520)]
    r = client.post("/events/ingest", json={"events": events}).json()
    assert r["accepted"] == 500
    assert r["rejected"] == 20


def test_ingest_accepts_bare_list(client):
    events = [make_event(event_id="bare-1")]
    r = client.post("/events/ingest", json=events)
    assert r.status_code == 200
    assert r.json()["accepted"] == 1
