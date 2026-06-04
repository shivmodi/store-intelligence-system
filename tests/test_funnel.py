# PROMPT: "Write pytest tests for GET /stores/{id}/funnel proving the funnel is
#   session-based (a re-entering visitor is counted once, not twice) and that
#   stage counts are monotonically non-increasing Entry>=ZoneVisit>=Billing>=
#   Purchase."
# CHANGES MADE: Built the re-entry case from explicit ENTRY/EXIT/REENTRY events
#   for one visitor_id and asserted entry count == 1; added the monotonicity
#   check against the real synthetic dataset rather than a toy one.
import csv
import os

from conftest import make_event
from synthetic import generate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _ingest(client, events):
    for i in range(0, len(events), 500):
        client.post("/events/ingest", json={"events": events[i:i + 500]})


def test_reentry_counted_once(client):
    vid = "VIS_reenter"
    events = [
        make_event(event_id="r1", visitor_id=vid, event_type="ENTRY",
                   timestamp="2026-04-10T12:00:00Z"),
        make_event(event_id="r2", visitor_id=vid, event_type="ZONE_ENTER",
                   zone_id="FOH", timestamp="2026-04-10T12:01:00Z"),
        make_event(event_id="r3", visitor_id=vid, event_type="EXIT",
                   timestamp="2026-04-10T12:05:00Z"),
        make_event(event_id="r4", visitor_id=vid, event_type="REENTRY",
                   timestamp="2026-04-10T12:15:00Z"),
        make_event(event_id="r5", visitor_id=vid, event_type="ZONE_ENTER",
                   zone_id="MAKEUP_UNIT", timestamp="2026-04-10T12:16:00Z"),
    ]
    _ingest(client, events)
    funnel = client.get("/stores/ST1008/funnel").json()
    entry_stage = next(s for s in funnel["stages"] if s["stage"] == "entry")
    assert entry_stage["count"] == 1          # one physical visitor, not two


def test_funnel_is_monotonic(client):
    pos = _pos_rows = None
    with open(os.path.join(ROOT, "data", "pos_transactions.csv"), newline="") as f:
        pos = list(csv.DictReader(f))
    _ingest(client, generate("ST1008", pos))
    stages = client.get("/stores/ST1008/funnel").json()["stages"]
    counts = [s["count"] for s in stages]
    assert counts == sorted(counts, reverse=True)   # non-increasing
    assert all(0 <= s["drop_off_pct_from_prev"] <= 100 for s in stages)


def test_funnel_empty_store(client):
    stages = client.get("/stores/ST_EMPTY/funnel").json()["stages"]
    assert all(s["count"] == 0 for s in stages)


def test_orphan_billing_events_do_not_inflate_later_funnel_stages(client):
    events = [
        make_event(event_id="o1", visitor_id="VIS_entry", event_type="ENTRY"),
        make_event(event_id="o2", visitor_id="VIS_billing_only",
                   event_type="BILLING_QUEUE_JOIN", zone_id="CASH_COUNTER",
                   metadata={"queue_depth": 3, "sku_zone": None, "session_seq": 1}),
    ]
    _ingest(client, events)
    stages = client.get("/stores/ST1008/funnel").json()["stages"]
    counts = [s["count"] for s in stages]
    assert counts == [1, 0, 0, 0]
    assert all(0 <= s["drop_off_pct_from_prev"] <= 100 for s in stages)
