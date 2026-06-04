"""Convert Purplle POS export into the challenge POS format.

Handles TWO raw CSV formats:

  Format A (old raw export — line-item level with invoice_number + salesperson):
      invoice_number, order_date, order_time, store_id, total_amount,
      employee_code, salesperson_name, ...

  Format B (sample transactions CSV — order_id level):
      order_id, order_date, order_time, store_id, product_id,
      brand_name, total_amount

Both are grouped to transaction-level (one row per unique checkout) and
converted to:
    store_id, transaction_id, timestamp, basket_value_inr

Date format: DD-MM-YYYY  |  Time: HH:MM:SS  |  Timezone: IST → UTC

Usage:
    python scripts/prepare_pos.py --raw data/raw/<file>.csv --out data/pos_transactions.csv
"""
import argparse
import csv
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def _to_utc_iso(order_date: str, order_time: str) -> str:
    dt = datetime.strptime(f"{order_date.strip()} {order_time.strip()}",
                           "%d-%m-%Y %H:%M:%S")
    return dt.replace(tzinfo=IST).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _detect_format(fieldnames):
    """Return 'A' (has invoice_number) or 'B' (has order_id/product_id)."""
    if "invoice_number" in fieldnames:
        return "A"
    return "B"


def convert(raw_path: str, out_path: str, roster_path: str) -> None:
    # baskets: key -> total amount
    baskets = defaultdict(float)
    meta = {}      # key -> (store_id, iso_ts)
    staff = {}     # employee_code -> name  (Format A only)

    with open(raw_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fmt = _detect_format(reader.fieldnames or [])

        for row in reader:
            store_id = row.get("store_id", "ST1008").strip()
            try:
                amount = float(row.get("total_amount") or 0)
            except ValueError:
                amount = 0.0

            if fmt == "A":
                key = row.get("invoice_number", "").strip()
                if not key:
                    continue
                # staff roster from salesperson columns
                code = (row.get("employee_code") or "").strip()
                name = (row.get("salesperson_name") or "").strip()
                if code and name:
                    staff[code] = name
            else:
                # Format B: group by store_id + order_date + order_time
                # (same timestamp = same customer checkout)
                key = f"{store_id}__{row.get('order_date','').strip()}__{row.get('order_time','').strip()}"
                if not key.replace("_", "").strip():
                    continue

            baskets[key] += amount
            if key not in meta:
                meta[key] = (
                    store_id,
                    _to_utc_iso(row["order_date"], row["order_time"]),
                )

    rows = []
    for i, (key, basket) in enumerate(
        sorted(baskets.items(), key=lambda kv: meta[kv[0]][1]), start=1
    ):
        store_id, ts = meta[key]
        txn_id = f"TXN_{i:05d}"
        rows.append((store_id, txn_id, ts, round(basket, 2)))

    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["store_id", "transaction_id", "timestamp", "basket_value_inr"])
        w.writerows(rows)

    roster = [{"employee_code": c, "name": n} for c, n in sorted(staff.items())]
    with open(roster_path, "w", encoding="utf-8") as f:
        json.dump({"staff_roster": roster}, f, indent=2)

    print(f"Wrote {len(rows)} transactions -> {out_path}")
    print(f"Wrote {len(roster)} staff members -> {roster_path}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="data/raw/Brigade_Bangalore_10_April_26.csv")
    ap.add_argument("--out", default="data/pos_transactions.csv")
    ap.add_argument("--roster", default="data/staff_roster.json")
    args = ap.parse_args()
    convert(args.raw, args.out, args.roster)


if __name__ == "__main__":
    main()
