"""Example API assertions (10) — run against a live instance.

Mirrors the style of the challenge's assertions.py: a small, self-contained
script that hits a running API and asserts the contract. Run it AFTER the stack
is up and the pipeline has ingested events:

    docker compose up --build          # in one terminal
    python assertions.py               # in another (defaults to localhost:8000)

Exit code 0 = all assertions passed.
"""
import json
import os
import sys
import urllib.request

API = os.getenv("API_URL", "http://localhost:8000")
STORE = os.getenv("STORE_ID", "ST1008")


def _get(path):
    with urllib.request.urlopen(f"{API}{path}", timeout=30) as r:
        return r.status, json.loads(r.read())


def _post(path, body):
    data = json.dumps(body).encode()
    req = urllib.request.Request(f"{API}{path}", data=data,
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, json.loads(r.read())


def _ev(eid, **kw):
    e = {"event_id": eid, "store_id": "ST_ASSERT", "camera_id": "CAM_ENTRY_01",
         "visitor_id": "VIS_a", "event_type": "ENTRY",
         "timestamp": "2026-04-10T12:00:00Z", "zone_id": None, "dwell_ms": 0,
         "is_staff": False, "confidence": 0.9,
         "metadata": {"queue_depth": None, "sku_zone": None, "session_seq": 1}}
    e.update(kw)
    return e


CHECKS = []


def check(name):
    def deco(fn):
        CHECKS.append((name, fn))
        return fn
    return deco


@check("1. /health returns 200 and reports database status")
def c1():
    s, b = _get("/health")
    assert s == 200 and "database" in b


@check("2. /metrics returns valid JSON with required keys")
def c2():
    s, b = _get(f"/stores/{STORE}/metrics")
    assert s == 200
    for k in ("unique_visitors", "conversion_rate", "avg_dwell_per_zone"):
        assert k in b


@check("3. conversion_rate is a ratio in [0, 1]")
def c3():
    _, b = _get(f"/stores/{STORE}/metrics")
    assert 0.0 <= b["conversion_rate"] <= 1.0


@check("4. zero-purchase store yields conversion 0.0, not null")
def c4():
    _, b = _get("/stores/ST_NONEXISTENT/metrics")
    assert b["conversion_rate"] == 0.0 and b["unique_visitors"] == 0


@check("5. funnel stages are monotonically non-increasing")
def c5():
    _, b = _get(f"/stores/{STORE}/funnel")
    counts = [s["count"] for s in b["stages"]]
    assert counts == sorted(counts, reverse=True)


@check("6. ingest is idempotent by event_id")
def c6():
    ev = [_ev("assert-idem-1")]
    _post("/events/ingest", {"events": ev})
    _, b = _post("/events/ingest", {"events": ev})
    assert b["duplicates"] >= 1 and b["accepted"] == 0


@check("7. ingest reports partial success on a malformed event")
def c7():
    _, b = _post("/events/ingest", {"events": [
        _ev("assert-ok-2"), {"event_id": "assert-bad", "store_id": "x"}]})
    assert b["rejected"] >= 1 and b["accepted"] >= 0


@check("8. heatmap scores are normalised to 0-100")
def c8():
    _, b = _get(f"/stores/{STORE}/heatmap")
    assert all(0 <= c["score"] <= 100 for c in b["cells"])


@check("9. anomalies response is a list with severity + suggested_action")
def c9():
    _, b = _get(f"/stores/{STORE}/anomalies")
    assert isinstance(b["anomalies"], list)
    for a in b["anomalies"]:
        assert a["severity"] in {"INFO", "WARN", "CRITICAL"} and a["suggested_action"]


@check("10. /health lists a per-store feed with a staleness flag")
def c10():
    _, b = _get("/health")
    assert isinstance(b["feeds"], list)
    assert all("stale" in f for f in b["feeds"])


def main():
    passed = 0
    for name, fn in CHECKS:
        try:
            fn()
            print(f"PASS  {name}")
            passed += 1
        except Exception as exc:
            print(f"FAIL  {name}  -> {exc}")
    print(f"\n{passed}/{len(CHECKS)} assertions passed")
    sys.exit(0 if passed == len(CHECKS) else 1)


if __name__ == "__main__":
    main()
