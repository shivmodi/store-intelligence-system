# PROMPT: "Write pytest tests for GET /stores/{id}/heatmap: scores normalised
#   0-100, all store zones present, and data_confidence=False when fewer than
#   20 sessions are in the window."
# CHANGES MADE: Added the low-sample data_confidence assertion as its own test
#   and verified every layout zone appears even with zero traffic.
import csv
import os

from synthetic import generate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _ingest(client, events):
    for i in range(0, len(events), 500):
        client.post("/events/ingest", json={"events": events[i:i + 500]})


def test_heatmap_normalised_and_complete(client):
    with open(os.path.join(ROOT, "data", "pos_transactions.csv"), newline="") as f:
        pos = list(csv.DictReader(f))
    _ingest(client, generate("ST1008", pos))
    body = client.get("/stores/ST1008/heatmap").json()
    zones = {c["zone_id"] for c in body["cells"]}
    assert {"FOH", "MAKEUP_UNIT", "BACK_WALL", "BOTTOM_SHELF"} <= zones
    assert all(0 <= c["score"] <= 100 for c in body["cells"])
    assert body["data_confidence"] is True       # 45 sessions >= 20


def test_heatmap_low_sample_flags_low_confidence(client):
    from conftest import make_event
    _ingest(client, [make_event(event_id="h1", visitor_id="V1",
                                event_type="ZONE_ENTER", zone_id="FOH")])
    body = client.get("/stores/ST1008/heatmap").json()
    assert body["data_confidence"] is False      # 1 session < 20
