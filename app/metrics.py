"""Real-time store metrics — the /metrics endpoint.

North Star: conversion_rate = converted unique visitors / unique visitors.
Staff are excluded throughout. Zero-traffic and zero-purchase are handled
explicitly (rates are 0.0, never null/NaN, never a divide-by-zero crash).
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

import config
import store_data
from db import EventRow
from models import MetricsResponse, ZoneDwell
from sessions import build_window


def _current_queue_depth(db: Session, store_id: str, cutoff: float) -> int:
    """Latest reported queue depth from billing-queue events in the window."""
    row = (
        db.query(EventRow)
        .filter(
            EventRow.store_id == store_id,
            EventRow.ts_epoch >= cutoff,
            EventRow.event_type == "BILLING_QUEUE_JOIN",
            EventRow.queue_depth.isnot(None),
        )
        .order_by(EventRow.ts_epoch.desc())
        .first()
    )
    return int(row.queue_depth) if row and row.queue_depth is not None else 0


def compute_metrics(db: Session, store_id: str,
                    window_hours: Optional[int] = None) -> MetricsResponse:
    win = build_window(db, store_id, window_hours)
    customers = win.customer_sessions

    unique_visitors = len(customers)
    converted = sum(1 for s in customers if s.converted)
    conversion_rate = round(converted / unique_visitors, 4) if unique_visitors else 0.0

    # avg dwell per zone across customer sessions
    zone_total: dict = {}
    zone_visits: dict = {}
    for s in customers:
        for zone, ms in s.dwell_by_zone.items():
            zone_total[zone] = zone_total.get(zone, 0.0) + ms
            zone_visits[zone] = zone_visits.get(zone, 0) + 1
    avg_dwell = [
        ZoneDwell(
            zone_id=z,
            avg_dwell_seconds=round(zone_total[z] / zone_visits[z] / 1000, 2),
            visits=zone_visits[z],
        )
        for z in sorted(zone_total)
    ]

    joined = [s for s in customers if s.joined_billing_queue]
    abandoned = [s for s in joined if s.abandoned and not s.converted]
    abandonment_rate = round(len(abandoned) / len(joined), 4) if joined else 0.0

    # POS transactions actually recorded in the window.
    txns = [t for t in store_data.get_transactions(store_id)
            if t.ts_epoch >= win.cutoff_epoch]

    return MetricsResponse(
        store_id=store_id,
        window_hours=win.window_hours,
        generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        unique_visitors=unique_visitors,
        converted_visitors=converted,
        conversion_rate=conversion_rate,
        avg_dwell_per_zone=avg_dwell,
        current_queue_depth=_current_queue_depth(db, store_id, win.cutoff_epoch),
        abandonment_rate=abandonment_rate,
        total_transactions=len(txns),
        is_open=store_data.is_open_now(store_id),
    )
