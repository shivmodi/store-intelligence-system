"""Session reconstruction + POS correlation.

The unit of analysis for every business metric is the *session*, identified by
visitor_id (the pipeline assigns a fresh visitor_id per visit, and REENTRY
reuses the original — so deduping by visitor_id collapses re-entries into one
visitor, which is exactly what the funnel/metrics require).

This module turns the flat events table into per-visitor session aggregates
and correlates billing presence with POS transactions to decide conversion.
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

import config
import store_data
from db import EventRow

logger = logging.getLogger("app.sessions")

BILLING_EVENTS = {"BILLING_QUEUE_JOIN", "BILLING_QUEUE_ABANDON"}


@dataclass
class VisitorSession:
    visitor_id: str
    is_staff: bool = False
    entered: bool = False
    zones_visited: set = field(default_factory=set)   # non-billing named zones
    joined_billing_queue: bool = False
    abandoned: bool = False
    billing_presence_epochs: List[float] = field(default_factory=list)
    dwell_by_zone: Dict[str, float] = field(default_factory=dict)  # zone -> ms
    converted: bool = False


@dataclass
class WindowData:
    store_id: str
    window_hours: int
    cutoff_epoch: float
    sessions: Dict[str, VisitorSession]
    billing_zone_ids: set

    @property
    def customer_sessions(self) -> List[VisitorSession]:
        return [s for s in self.sessions.values() if not s.is_staff]


def reference_now(db: Session, store_id: str) -> float:
    """The 'now' the analytics window ends at.

    We anchor to the store's most recent event (falling back to wall-clock when
    a store has no events). This makes the API correct for BOTH live feeds and
    replayed/historical datasets: a reviewer can ingest a day from last month
    and the default 24h window still covers it, instead of returning an empty
    'today'. Liveness concerns (STALE_FEED in /health) deliberately use the real
    wall clock instead — see health.py.
    """
    latest = (
        db.query(func.max(EventRow.ts_epoch))
        .filter(EventRow.store_id == store_id).scalar()
    )
    # Anchor to the latest event so a replayed historical day is fully covered
    # by the default window. A live feed's latest event is ~now anyway.
    return latest if latest else datetime.now(timezone.utc).timestamp()


def build_window(db: Session, store_id: str,
                 window_hours: Optional[int] = None) -> WindowData:
    window_hours = window_hours or config.METRICS_WINDOW_HOURS
    cutoff = reference_now(db, store_id) - window_hours * 3600

    layout = store_data.get_layout(store_id)
    billing_zone_ids = set(layout.billing_zones) if layout else set()

    rows = (
        db.query(EventRow)
        .filter(EventRow.store_id == store_id, EventRow.ts_epoch >= cutoff)
        .order_by(EventRow.ts_epoch)
        .all()
    )

    sessions: Dict[str, VisitorSession] = {}
    for r in rows:
        s = sessions.get(r.visitor_id)
        if s is None:
            s = VisitorSession(visitor_id=r.visitor_id)
            sessions[r.visitor_id] = s
        if r.is_staff:
            s.is_staff = True

        et = r.event_type
        in_billing_zone = (r.zone_id in billing_zone_ids) if r.zone_id else False

        if et in ("ENTRY", "REENTRY"):
            s.entered = True
        elif et == "ZONE_ENTER" and r.zone_id and not in_billing_zone:
            s.zones_visited.add(r.zone_id)
        elif et == "BILLING_QUEUE_JOIN":
            s.joined_billing_queue = True
            s.billing_presence_epochs.append(r.ts_epoch)
        elif et == "BILLING_QUEUE_ABANDON":
            s.abandoned = True
            s.billing_presence_epochs.append(r.ts_epoch)

        # Any presence in a billing zone also counts for POS correlation.
        if in_billing_zone:
            s.billing_presence_epochs.append(r.ts_epoch)

        # Accumulate dwell time per zone (dwell-bearing events carry dwell_ms).
        if r.zone_id and r.dwell_ms:
            s.dwell_by_zone[r.zone_id] = s.dwell_by_zone.get(r.zone_id, 0.0) + r.dwell_ms

    _correlate_pos(store_id, sessions)
    return WindowData(store_id, window_hours, cutoff, sessions, billing_zone_ids)


def _correlate_pos(store_id: str, sessions: Dict[str, VisitorSession]) -> None:
    """Mark sessions converted if billing presence precedes a POS txn.

    Per the brief: a visitor in the billing zone within POS_CORRELATION_MINUTES
    *before* a transaction timestamp is a converted visitor for that session.
    Each transaction converts at most one visitor (closest preceding presence)
    so conversions can't exceed transactions.
    """
    txns = sorted(store_data.get_transactions(store_id), key=lambda t: t.ts_epoch)
    window = config.POS_CORRELATION_MINUTES * 60

    # Candidate (visitor, presence_epoch) pairs.
    candidates = []
    for s in sessions.values():
        if s.is_staff:
            continue
        for ep in s.billing_presence_epochs:
            candidates.append((ep, s))

    used_visitors = set()
    for txn in txns:
        best = None
        best_ep = -1.0
        for ep, s in candidates:
            if s.visitor_id in used_visitors:
                continue
            if txn.ts_epoch - window <= ep <= txn.ts_epoch and ep > best_ep:
                best, best_ep = s, ep
        if best is not None:
            best.converted = True
            used_visitors.add(best.visitor_id)
