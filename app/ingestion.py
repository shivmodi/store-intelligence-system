"""Event ingestion: validate, deduplicate, persist.

Design points that map directly to Part B requirements:
  * Idempotent by event_id — duplicates (in-DB or within the same batch) are
    counted, not re-inserted, so re-POSTing a payload is safe.
  * Partial success — a malformed event is rejected individually with a
    structured error; the rest of the batch still persists. The endpoint never
    returns 5xx for bad event data (only for infra failure → 503).
  * Batch cap — at most INGEST_MAX_BATCH events per call.
"""
import json
import logging
from typing import List

from pydantic import ValidationError
from sqlalchemy.orm import Session

import config
from db import EventRow
from models import Event, EventError, IngestResponse
from store_data import _epoch

logger = logging.getLogger("app.ingestion")


def ingest_events(raw_events: List[dict], db: Session) -> IngestResponse:
    received = len(raw_events)
    errors: List[EventError] = []
    accepted = duplicates = rejected = 0

    if received > config.INGEST_MAX_BATCH:
        # Reject the overflow tail rather than the whole batch.
        for i in range(config.INGEST_MAX_BATCH, received):
            errors.append(EventError(
                index=i, error=f"batch exceeds max {config.INGEST_MAX_BATCH}"))
        raw_events = raw_events[: config.INGEST_MAX_BATCH]
        rejected += received - config.INGEST_MAX_BATCH

    # Validate each event independently (partial success).
    valid: List[Event] = []
    for i, raw in enumerate(raw_events):
        try:
            valid.append(Event.model_validate(raw))
        except ValidationError as exc:
            rejected += 1
            errors.append(EventError(
                index=i,
                event_id=(raw or {}).get("event_id"),
                error="; ".join(e["msg"] for e in exc.errors()),
            ))

    if not valid:
        return IngestResponse(received=received, accepted=0,
                              duplicates=duplicates, rejected=rejected,
                              errors=errors)

    # Existing ids in DB (idempotency).
    ids = [e.event_id for e in valid]
    existing = {
        r.event_id for r in
        db.query(EventRow.event_id).filter(EventRow.event_id.in_(ids)).all()
    }

    seen_in_batch = set()
    for e in valid:
        if e.event_id in existing or e.event_id in seen_in_batch:
            duplicates += 1
            continue
        seen_in_batch.add(e.event_id)
        db.add(EventRow(
            event_id=e.event_id,
            store_id=e.store_id,
            camera_id=e.camera_id,
            visitor_id=e.visitor_id,
            event_type=e.event_type.value,
            timestamp=e.timestamp,
            ts_epoch=_epoch(e.timestamp),
            zone_id=e.zone_id,
            dwell_ms=e.dwell_ms,
            is_staff=e.is_staff,
            confidence=e.confidence,
            queue_depth=e.metadata.queue_depth,
            sku_zone=e.metadata.sku_zone,
            session_seq=e.metadata.session_seq,
            raw_metadata=json.dumps(e.metadata.model_dump()),
        ))
        accepted += 1

    db.commit()
    logger.info("ingest: received=%d accepted=%d duplicates=%d rejected=%d",
                received, accepted, duplicates, rejected)
    return IngestResponse(received=received, accepted=accepted,
                          duplicates=duplicates, rejected=rejected,
                          errors=errors)
