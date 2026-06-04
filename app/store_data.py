"""Loads static store reference data: layout (zones/cameras/staff) and POS.

These are read once at startup. POS transactions are the ground truth for the
North Star metric (conversion rate): a visitor seen in the billing zone within
POS_CORRELATION_MINUTES before a transaction is counted as converted.
"""
import csv
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional

import config

logger = logging.getLogger("app.store_data")


@dataclass
class Zone:
    zone_id: str
    camera_id: str
    is_billing: bool
    is_entry_threshold: bool
    sku_zone: Optional[str]


@dataclass
class Transaction:
    store_id: str
    transaction_id: str
    timestamp: str
    ts_epoch: float
    basket_value_inr: float


@dataclass
class StoreLayout:
    store_id: str
    store_name: str
    zones: Dict[str, Zone] = field(default_factory=dict)
    staff_names: set = field(default_factory=set)
    open_time: str = "00:00"
    close_time: str = "23:59"

    @property
    def billing_zones(self) -> List[str]:
        return [z.zone_id for z in self.zones.values() if z.is_billing]


_layouts: Dict[str, StoreLayout] = {}
_pos: Dict[str, List[Transaction]] = {}


def _epoch(iso: str) -> float:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def load() -> None:
    """Load layout + POS into module-level caches. Safe to call repeatedly."""
    _layouts.clear()
    _pos.clear()

    # --- store layout(s) ---
    try:
        with open(config.STORE_LAYOUT_PATH, encoding="utf-8") as f:
            data = json.load(f)
        layouts = data if isinstance(data, list) else [data]
        for ld in layouts:
            zones = {
                z["zone_id"]: Zone(
                    zone_id=z["zone_id"],
                    camera_id=z.get("camera_id", ""),
                    is_billing=bool(z.get("is_billing")),
                    is_entry_threshold=bool(z.get("is_entry_threshold")),
                    sku_zone=z.get("sku_zone"),
                )
                for z in ld.get("zones", [])
            }
            staff = {s["name"].strip().lower()
                     for s in ld.get("staff_roster", []) if s.get("name")}
            hours = ld.get("open_hours", {})
            _layouts[ld["store_id"]] = StoreLayout(
                store_id=ld["store_id"],
                store_name=ld.get("store_name", ld["store_id"]),
                zones=zones,
                staff_names=staff,
                open_time=hours.get("open", "00:00"),
                close_time=hours.get("close", "23:59"),
            )
        logger.info("Loaded %d store layout(s).", len(_layouts))
    except FileNotFoundError:
        logger.warning("store_layout.json not found at %s", config.STORE_LAYOUT_PATH)

    # --- POS transactions ---
    try:
        with open(config.POS_PATH, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                ts = row["timestamp"].strip()
                txn = Transaction(
                    store_id=row["store_id"].strip(),
                    transaction_id=row["transaction_id"].strip(),
                    timestamp=ts,
                    ts_epoch=_epoch(ts),
                    basket_value_inr=float(row.get("basket_value_inr") or 0),
                )
                _pos.setdefault(txn.store_id, []).append(txn)
        total = sum(len(v) for v in _pos.values())
        logger.info("Loaded %d POS transactions across %d store(s).",
                    total, len(_pos))
    except FileNotFoundError:
        logger.warning("pos_transactions.csv not found at %s", config.POS_PATH)


def get_layout(store_id: str) -> Optional[StoreLayout]:
    return _layouts.get(store_id)


def get_transactions(store_id: str) -> List[Transaction]:
    return _pos.get(store_id, [])


def is_open_now(store_id: str, now: Optional[datetime] = None) -> bool:
    layout = _layouts.get(store_id)
    if not layout:
        return True
    now = now or datetime.now(timezone.utc)
    hhmm = now.strftime("%H:%M")
    return layout.open_time <= hhmm <= layout.close_time
