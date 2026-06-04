"""Operational anomaly detection — the /anomalies endpoint.

Three detectors, each with severity (INFO/WARN/CRITICAL) and a
suggested_action an on-call/store manager can act on:
  * BILLING_QUEUE_SPIKE — current queue depth at/over threshold.
  * CONVERSION_DROP     — today's conversion materially below the 7-day average.
  * DEAD_ZONE           — a named zone with no visits for DEAD_ZONE_MINUTES.
"""
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

import config
import store_data
from db import EventRow
from metrics import _current_queue_depth, compute_metrics
from models import Anomaly, AnomaliesResponse
from sessions import build_window, reference_now


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _conversion_for_range(db: Session, store_id: str,
                          start_epoch: float, end_epoch: float) -> Optional[float]:
    """Conversion rate over an arbitrary [start, end) range (or None if empty)."""
    rows = (
        db.query(EventRow)
        .filter(EventRow.store_id == store_id,
                EventRow.ts_epoch >= start_epoch,
                EventRow.ts_epoch < end_epoch,
                EventRow.is_staff.is_(False))
        .all()
    )
    visitors = {r.visitor_id for r in rows}
    if not visitors:
        return None
    billing_zones = set(store_data.get_layout(store_id).billing_zones) \
        if store_data.get_layout(store_id) else set()
    presence: dict = {}
    for r in rows:
        if r.event_type in ("BILLING_QUEUE_JOIN", "BILLING_QUEUE_ABANDON") or \
                (r.zone_id and r.zone_id in billing_zones):
            presence.setdefault(r.visitor_id, []).append(r.ts_epoch)
    window = config.POS_CORRELATION_MINUTES * 60
    converted = set()
    for txn in store_data.get_transactions(store_id):
        if not (start_epoch <= txn.ts_epoch < end_epoch):
            continue
        for vid, eps in presence.items():
            if vid in converted:
                continue
            if any(txn.ts_epoch - window <= e <= txn.ts_epoch for e in eps):
                converted.add(vid)
                break
    return len(converted) / len(visitors)


def detect_anomalies(db: Session, store_id: str) -> AnomaliesResponse:
    anomalies: List[Anomaly] = []
    # Anchor operational detectors to the store's latest event frame so they
    # work on replayed/historical data as well as live feeds (see sessions.py).
    now = reference_now(db, store_id)

    # --- queue spike ---
    cutoff = now - config.METRICS_WINDOW_HOURS * 3600
    depth = _current_queue_depth(db, store_id, cutoff)
    if depth >= config.QUEUE_SPIKE_DEPTH:
        sev = "CRITICAL" if depth >= config.QUEUE_SPIKE_DEPTH * 2 else "WARN"
        anomalies.append(Anomaly(
            type="BILLING_QUEUE_SPIKE", severity=sev, zone_id="CASH_COUNTER",
            description=f"Billing queue depth is {depth} "
                        f"(threshold {config.QUEUE_SPIKE_DEPTH}).",
            suggested_action="Open an additional billing counter / call floor "
                             "staff to assist at checkout.",
            detected_at=_now_iso(),
        ))

    # --- conversion drop vs 7-day average ---
    today = _conversion_for_range(db, store_id, now - 24 * 3600, now)
    baseline = _conversion_for_range(db, store_id, now - 8 * 24 * 3600,
                                     now - 24 * 3600)
    if today is not None and baseline and baseline > 0:
        drop_pct = (baseline - today) / baseline * 100
        if drop_pct >= config.CONVERSION_DROP_PCT:
            sev = "CRITICAL" if drop_pct >= config.CONVERSION_DROP_PCT * 1.5 else "WARN"
            anomalies.append(Anomaly(
                type="CONVERSION_DROP", severity=sev, zone_id=None,
                description=f"Conversion {today:.0%} is {drop_pct:.0f}% below the "
                            f"7-day average of {baseline:.0%}.",
                suggested_action="Check staffing, promotions and any billing "
                                 "outage; compare against neighbouring stores.",
                detected_at=_now_iso(),
            ))

    # --- dead zones (named zone idle too long while store is active) ---
    layout = store_data.get_layout(store_id)
    if layout:
        idle_cut = config.DEAD_ZONE_MINUTES * 60
        last_per_zone = dict(
            db.query(EventRow.zone_id, func.max(EventRow.ts_epoch))
            .filter(EventRow.store_id == store_id,
                    EventRow.zone_id.isnot(None))
            .group_by(EventRow.zone_id)
            .all()
        )
        # Only flag dead zones if the store has seen *any* recent activity
        # (otherwise an empty-store window would flag every zone).
        any_recent = any((now - ts) <= idle_cut for ts in last_per_zone.values())
        if any_recent:
            for zone_id, z in layout.zones.items():
                if z.is_entry_threshold or z.is_billing:
                    continue
                last = last_per_zone.get(zone_id)
                if last is None or (now - last) > idle_cut:
                    anomalies.append(Anomaly(
                        type="DEAD_ZONE", severity="INFO", zone_id=zone_id,
                        description=f"No visits to '{zone_id}' in the last "
                                    f"{config.DEAD_ZONE_MINUTES} min.",
                        suggested_action="Verify merchandising/lighting in the "
                                         "zone; consider a promo or staff nudge.",
                        detected_at=_now_iso(),
                    ))

    return AnomaliesResponse(store_id=store_id, anomalies=anomalies)
