# PROMPT: "Write pytest tests for GET /stores/{id}/metrics. Cover: empty store
#   (zero traffic), an all-staff window (staff excluded), a zero-purchase store
#   (conversion 0.0 not null), and a real conversion check where converted
#   visitors equal the number of correlated POS transactions."
# CHANGES MADE: Used the project's own synthetic generator seeded with the REAL
#   pos_transactions.csv so the conversion assertion is a genuine end-to-end
#   correlation check, not a hand-mocked number. Kept the expected visitor count
#   tied to the generator contract: one converter per POS row plus 22 non-staff
#   non-converters. Added the staff-exclusion case as a separate test rather
#   than folding it in.
import csv
import os

from conftest import make_event
from synthetic import generate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _ingest(client, events):
    for i in range(0, len(events), 500):
        client.post("/events/ingest", json={"events": events[i:i + 500]})


def _pos_rows():
    with open(os.path.join(ROOT, "data", "pos_transactions.csv"), newline="") as f:
        return list(csv.DictReader(f))


def test_empty_store_zero_traffic(client):
    body = client.get("/stores/ST_EMPTY/metrics").json()
    assert body["unique_visitors"] == 0
    assert body["conversion_rate"] == 0.0          # not null, no divide-by-zero
    assert body["avg_dwell_per_zone"] == []


def test_staff_are_excluded(client):
    events = [
        make_event(event_id="s1", visitor_id="STAFF_1", event_type="ENTRY",
                   is_staff=True),
        make_event(event_id="s2", visitor_id="STAFF_1", event_type="ZONE_ENTER",
                   zone_id="MAKEUP_UNIT", is_staff=True),
    ]
    _ingest(client, events)
    body = client.get("/stores/ST1008/metrics").json()
    assert body["unique_visitors"] == 0            # staff don't count
    assert body["conversion_rate"] == 0.0


def test_zero_purchase_store_returns_zero_not_null(client):
    # A store with no POS rows: a visitor browses + reaches billing but there is
    # no transaction to correlate, so conversion must be exactly 0.0.
    events = [
        make_event(event_id="z1", store_id="ST_NOPOS", visitor_id="V1",
                   event_type="ENTRY"),
        make_event(event_id="z2", store_id="ST_NOPOS", visitor_id="V1",
                   event_type="BILLING_QUEUE_JOIN", zone_id="CASH_COUNTER",
                   metadata={"queue_depth": 1, "sku_zone": None, "session_seq": 2}),
    ]
    _ingest(client, events)
    body = client.get("/stores/ST_NOPOS/metrics").json()
    assert body["unique_visitors"] == 1
    assert body["converted_visitors"] == 0
    assert body["conversion_rate"] == 0.0


def test_real_conversion_matches_pos(client):
    pos = _pos_rows()
    events = generate("ST1008", pos)          # deterministic (seed=42)
    _ingest(client, events)
    body = client.get("/stores/ST1008/metrics").json()
    assert body["total_transactions"] == len(pos)
    assert body["converted_visitors"] == len(pos)   # one visitor per POS txn
    assert body["unique_visitors"] == len(pos) + 22  # converters + browsers (no staff)
    assert 0.4 < body["conversion_rate"] < 0.6
    # staff roam many zones but never appear in customer metrics
    assert body["current_queue_depth"] >= 1
