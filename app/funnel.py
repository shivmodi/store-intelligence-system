"""Conversion funnel — the /funnel endpoint.

Stages: Entry -> Zone Visit -> Billing Queue -> Purchase. The unit is the
session (visitor_id), so a re-entering customer is one visitor at every stage
(no double counting). Drop-off % is measured stage-to-stage.
"""
from typing import List, Optional

from sqlalchemy.orm import Session

from models import FunnelResponse, FunnelStage
from sessions import build_window


def _drop(prev: int, cur: int) -> float:
    if prev <= 0:
        return 0.0
    return round((prev - cur) / prev * 100, 2)


def compute_funnel(db: Session, store_id: str,
                   window_hours: Optional[int] = None) -> FunnelResponse:
    win = build_window(db, store_id, window_hours)
    customers = win.customer_sessions

    entered_sessions = [s for s in customers if s.entered]
    zone_sessions = [s for s in entered_sessions if s.zones_visited]
    billing_sessions = [s for s in zone_sessions if s.joined_billing_queue]
    purchase_sessions = [s for s in billing_sessions if s.converted]

    entry = len(entered_sessions)
    zone_visit = len(zone_sessions)
    billing_queue = len(billing_sessions)
    purchase = len(purchase_sessions)

    stages: List[FunnelStage] = [
        FunnelStage(stage="entry", count=entry, drop_off_pct_from_prev=0.0),
        FunnelStage(stage="zone_visit", count=zone_visit,
                    drop_off_pct_from_prev=_drop(entry, zone_visit)),
        FunnelStage(stage="billing_queue", count=billing_queue,
                    drop_off_pct_from_prev=_drop(zone_visit, billing_queue)),
        FunnelStage(stage="purchase", count=purchase,
                    drop_off_pct_from_prev=_drop(billing_queue, purchase)),
    ]

    overall = round(purchase / entry * 100, 2) if entry else 0.0
    return FunnelResponse(store_id=store_id, window_hours=win.window_hours,
                          stages=stages, overall_conversion_pct=overall)
