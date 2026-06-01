"""Analytics endpoints — summary, heatmap, trends and recent events.

Aggregates over the persisted `events` and `analytics_snapshots` tables.
"""
import logging
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

import redis_client
from database import AnalyticsSnapshot, Event, get_db
from models import (AnalyticsSummary, EventOut, HeatmapResponse, HeatmapZone,
                    TrendPoint, TrendsResponse)

logger = logging.getLogger("backend.analytics")
router = APIRouter(prefix="/analytics", tags=["analytics"])


def _since(hours: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(hours=hours)


@router.get("/summary", response_model=AnalyticsSummary)
def summary(hours: int = Query(24, ge=1, le=168),
            db: Session = Depends(get_db)) -> AnalyticsSummary:
    since = _since(hours)
    events = db.query(Event).filter(Event.timestamp >= since).all()

    breakdown = Counter(e.event_type for e in events)
    visitors = breakdown.get("PERSON_ENTERED", 0)

    # Peak hour by event volume.
    by_hour = Counter()
    for e in events:
        by_hour[e.timestamp.astimezone(timezone.utc).strftime("%Y-%m-%d %H:00")] += 1
    peak_hour, peak_count = (None, 0)
    if by_hour:
        peak_hour, peak_count = by_hour.most_common(1)[0]

    # Busiest zone (by events that carry a zone).
    by_zone = Counter(e.zone for e in events if e.zone)
    busiest_zone = by_zone.most_common(1)[0][0] if by_zone else None

    avg_dwell = (
        db.query(func.avg(AnalyticsSnapshot.avg_dwell_time))
        .filter(AnalyticsSnapshot.timestamp >= since).scalar()
    ) or 0.0

    return AnalyticsSummary(
        window_hours=hours,
        total_events=len(events),
        unique_visitors_estimate=visitors,
        avg_dwell_seconds=round(float(avg_dwell), 1),
        peak_hour=peak_hour,
        peak_hour_count=peak_count,
        busiest_zone=busiest_zone,
        event_type_breakdown=dict(breakdown),
    )


@router.get("/heatmap", response_model=HeatmapResponse)
def heatmap(hours: int = Query(24, ge=1, le=168),
            db: Session = Depends(get_db)) -> HeatmapResponse:
    since = _since(hours)
    snapshots = (db.query(AnalyticsSnapshot)
                 .filter(AnalyticsSnapshot.timestamp >= since).all())
    live = redis_client.get_occupancy().get("zone_counts", {})

    zones: List[HeatmapZone] = []
    # Build per-zone stats from snapshots; include all known live zones.
    known = set(live.keys())
    for snap in snapshots:
        known.update((snap.zone_counts or {}).keys())

    for zone in sorted(known):
        series = [int((s.zone_counts or {}).get(zone, 0)) for s in snapshots]
        avg = round(sum(series) / len(series), 2) if series else 0.0
        peak = max(series) if series else 0
        zones.append(HeatmapZone(
            zone=zone, current=int(live.get(zone, 0)), avg=avg, peak=peak))

    return HeatmapResponse(zones=zones)


@router.get("/trends", response_model=TrendsResponse)
def trends(hours: int = Query(24, ge=1, le=168),
           db: Session = Depends(get_db)) -> TrendsResponse:
    since = _since(hours)

    # Occupancy series from snapshots, bucketed by hour.
    snaps = (db.query(AnalyticsSnapshot)
             .filter(AnalyticsSnapshot.timestamp >= since)
             .order_by(AnalyticsSnapshot.timestamp).all())
    occ_by_bucket = {}
    for s in snaps:
        bucket = s.timestamp.astimezone(timezone.utc).strftime("%Y-%m-%d %H:00")
        occ_by_bucket.setdefault(bucket, []).append(s.total_count)

    # Event counts per hour.
    events = db.query(Event).filter(Event.timestamp >= since).all()
    ev_by_bucket = Counter(
        e.timestamp.astimezone(timezone.utc).strftime("%Y-%m-%d %H:00")
        for e in events
    )

    buckets = sorted(set(occ_by_bucket) | set(ev_by_bucket))
    points = []
    for b in buckets:
        occ_vals = occ_by_bucket.get(b, [])
        avg_occ = round(sum(occ_vals) / len(occ_vals)) if occ_vals else 0
        points.append(TrendPoint(
            bucket=b, total_count=avg_occ, event_count=ev_by_bucket.get(b, 0)))

    return TrendsResponse(window_hours=hours, points=points)


@router.get("/events", response_model=List[EventOut])
def recent_events(limit: int = Query(50, ge=1, le=500),
                  event_type: str = Query(None),
                  db: Session = Depends(get_db)) -> List[EventOut]:
    q = db.query(Event)
    if event_type:
        q = q.filter(Event.event_type == event_type)
    rows = q.order_by(Event.timestamp.desc()).limit(limit).all()
    return [
        EventOut(
            id=str(e.id), timestamp=e.timestamp, event_type=e.event_type,
            zone=e.zone, count=e.count, severity=e.severity,
            metadata=e.event_metadata or {},
        )
        for e in rows
    ]
