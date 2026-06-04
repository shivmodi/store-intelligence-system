"""Detection pipeline entrypoint — clips/synthetic -> events -> ingest API.

Modes:
  --mode synthetic  (default): generate a realistic, POS-aligned day of events
                    for the store without needing video. Always works.
  --mode video      : run YOLO + tracker over real CCTV clips (detect.py).
                      Used when the challenge clips are present in --clips.

Output: writes data/sample_events.jsonl and (unless --no-ingest) POSTs the
events to the API at --api-url. With --realtime the events are replayed paced
by their own timestamps so the dashboard updates live (Part E).
"""
import argparse
import csv
import os
import sys
from typing import List

sys.path.insert(0, os.path.dirname(__file__))

import emit  # noqa: E402


def _load_pos(path: str) -> List[dict]:
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["synthetic", "video"], default="synthetic")
    ap.add_argument("--store-id", default="ST1008")
    ap.add_argument("--pos", default="data/pos_transactions.csv")
    ap.add_argument("--clips", default="data/clips", help="dir of CCTV clips (video mode)")
    ap.add_argument("--layout", default="data/store_layout.json")
    ap.add_argument("--out", default="data/sample_events.jsonl")
    ap.add_argument("--api-url", default=os.getenv("API_URL", "http://localhost:8000"))
    ap.add_argument("--no-ingest", action="store_true")
    ap.add_argument("--realtime", action="store_true",
                    help="replay paced by timestamps (live dashboard demo)")
    ap.add_argument("--speed", type=float, default=120.0)
    args = ap.parse_args()

    pos_rows = _load_pos(args.pos)

    if args.mode == "video":
        from detect import process_clips
        events = process_clips(args.clips, args.layout, args.store_id, pos_rows)
    else:
        from synthetic import generate
        events = generate(args.store_id, pos_rows)

    emit.write_jsonl(events, args.out)
    print(f"Generated {len(events)} events for {args.store_id}.")

    if not args.no_ingest:
        totals = emit.ingest(args.api_url, events, realtime=args.realtime,
                             speed=args.speed)
        print(f"Ingest totals: {totals}")


if __name__ == "__main__":
    main()
