"""Health / liveness — the /health endpoint.

This is the first thing an on-call engineer checks, so it must be accurate:
  * database connectivity (a real SELECT, not a guess);
  * the last event timestamp per store;
  * a STALE_FEED warning when a store's most recent event is > N minutes old.
"""
from datetime import datetime, timezone
from typing import List

from sqlalchemy import func, text
from sqlalchemy.orm import Session

import config
import store_data
from db import EventRow, engine
from models import HealthResponse, StoreFeed


def _db_ok() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def compute_health(db: Session) -> HealthResponse:
    db_ok = _db_ok()
    feeds: List[StoreFeed] = []
    warnings: List[str] = []
    now = datetime.now(timezone.utc).timestamp()

    known_stores = set()
    # stores we know about from layout(s)
    for sid in list(getattr(store_data, "_layouts", {}).keys()):
        known_stores.add(sid)

    last_rows = []
    if db_ok:
        try:
            last_rows = (
                db.query(EventRow.store_id, func.max(EventRow.ts_epoch),
                         func.max(EventRow.timestamp))
                .group_by(EventRow.store_id).all()
            )
        except Exception:
            db_ok = False

    seen = {}
    for store_id, ts_epoch, ts_iso in last_rows:
        seen[store_id] = (ts_epoch, ts_iso)
        known_stores.add(store_id)

    stale_cut = config.STALE_FEED_MINUTES * 60
    for store_id in sorted(known_stores):
        if store_id in seen:
            ts_epoch, ts_iso = seen[store_id]
            lag = round(now - ts_epoch, 1)
            stale = lag > stale_cut
            feeds.append(StoreFeed(store_id=store_id, last_event_at=ts_iso,
                                   lag_seconds=lag, stale=stale))
            if stale:
                warnings.append(
                    f"STALE_FEED: {store_id} last event {int(lag // 60)} min ago")
        else:
            feeds.append(StoreFeed(store_id=store_id, last_event_at=None,
                                   lag_seconds=None, stale=True))
            warnings.append(f"STALE_FEED: {store_id} has no events yet")

    status = "ok" if db_ok else "degraded"
    return HealthResponse(status=status, database=db_ok, feeds=feeds,
                          warnings=warnings)
