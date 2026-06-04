"""Event emission helpers — write to JSONL and/or POST to the ingest API.

Uses only the standard library (urllib) so the synthetic pipeline needs no
heavy dependencies. Events are POSTed in batches of <= 500 to respect the
ingest contract.
"""
import json
import time
import urllib.error
import urllib.request
from typing import List

BATCH = 500


def write_jsonl(events: List[dict], path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e) + "\n")
    print(f"Wrote {len(events)} events -> {path}")


def post_batch(api_url: str, events: List[dict], timeout: float = 30.0) -> dict:
    body = json.dumps({"events": events}).encode("utf-8")
    req = urllib.request.Request(
        f"{api_url.rstrip('/')}/events/ingest", data=body,
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def ingest(api_url: str, events: List[dict], realtime: bool = False,
           speed: float = 60.0) -> dict:
    """POST events to the API.

    realtime=True replays events paced by their timestamps (accelerated by
    `speed`x) so a dashboard shows them arriving live; otherwise events are
    sent as fast as possible in batches.
    """
    totals = {"received": 0, "accepted": 0, "duplicates": 0, "rejected": 0}
    for i in range(0, len(events), BATCH):
        chunk = events[i:i + BATCH]
        try:
            r = post_batch(api_url, chunk)
            for k in totals:
                totals[k] += r.get(k, 0)
            print(f"  batch {i // BATCH + 1}: {r}")
        except urllib.error.URLError as exc:
            print(f"  ingest failed (is the API up at {api_url}?): {exc}")
            break
        if realtime:
            time.sleep(len(chunk) / speed)
    return totals
