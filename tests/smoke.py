"""Ad-hoc end-to-end smoke check (not part of the pytest suite).

Generates synthetic events, ingests them via the in-process API, then prints
every analytics endpoint so we can eyeball correctness against the real POS.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))

os.environ.setdefault("DATABASE_URL", "sqlite:///" + os.path.join(ROOT, "data", "smoke.db"))

# fresh db
_dbf = os.path.join(ROOT, "data", "smoke.db")
if os.path.exists(_dbf):
    os.remove(_dbf)

from fastapi.testclient import TestClient  # noqa: E402
import main  # noqa: E402
from synthetic import generate  # noqa: E402
import csv  # noqa: E402

main._startup()
client = TestClient(main.app)

with open(os.path.join(ROOT, "data", "pos_transactions.csv"), newline="") as f:
    pos = list(csv.DictReader(f))

events = generate("ST1008", pos)
print(f"generated {len(events)} events")

# ingest in batches of 500 (respecting the cap); twice to prove idempotency
def _ingest_all():
    tot = {"received": 0, "accepted": 0, "duplicates": 0, "rejected": 0}
    for i in range(0, len(events), 500):
        r = client.post("/events/ingest", json={"events": events[i:i + 500]}).json()
        for k in tot:
            tot[k] += r.get(k, 0)
    return tot

print("ingest #1:", _ingest_all())
print("ingest #2 (idempotent):", _ingest_all())

for path in ["/stores/ST1008/metrics", "/stores/ST1008/funnel",
             "/stores/ST1008/heatmap", "/stores/ST1008/anomalies", "/health"]:
    resp = client.get(path)
    print("\n==", path, resp.status_code, "==")
    print(json.dumps(resp.json(), indent=2)[:1400])
