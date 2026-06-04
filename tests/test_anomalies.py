# PROMPT: "Write pytest tests for GET /stores/{id}/anomalies. Verify a billing
#   queue spike is detected with a severity and suggested_action, and that an
#   empty store returns no anomalies without crashing."
# CHANGES MADE: Drove the spike from real BILLING_QUEUE_JOIN events carrying
#   queue_depth (rather than patching internals) and asserted the response
#   contract (type/severity/suggested_action) the dashboard relies on.
from conftest import make_event


def _ingest(client, events):
    for i in range(0, len(events), 500):
        client.post("/events/ingest", json={"events": events[i:i + 500]})


def test_queue_spike_detected(client):
    events = [
        make_event(event_id="q0", visitor_id="V0", event_type="ENTRY",
                   timestamp="2026-04-10T12:00:00Z"),
        make_event(event_id="q1", visitor_id="V0", event_type="BILLING_QUEUE_JOIN",
                   zone_id="CASH_COUNTER", timestamp="2026-04-10T12:01:00Z",
                   metadata={"queue_depth": 9, "sku_zone": None, "session_seq": 2}),
    ]
    _ingest(client, events)
    body = client.get("/stores/ST1008/anomalies").json()
    spikes = [a for a in body["anomalies"] if a["type"] == "BILLING_QUEUE_SPIKE"]
    assert spikes, "expected a queue spike anomaly"
    a = spikes[0]
    assert a["severity"] in {"WARN", "CRITICAL"}
    assert a["suggested_action"]               # actionable string present


def test_empty_store_no_anomalies(client):
    body = client.get("/stores/ST_EMPTY/anomalies").json()
    assert body["anomalies"] == []             # no crash, no false positives
