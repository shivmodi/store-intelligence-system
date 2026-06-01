"""Rule-based anomaly / event detection.

Consumes per-frame ZoneSnapshots and emits structured events. Keeps a small
amount of temporal state (previous totals, dead-zone timers) to detect
spikes, loitering and inactivity. All thresholds come from config.
"""
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Dict, List

import config
from zone_analyzer import ZoneSnapshot

logger = logging.getLogger("ai.anomaly")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_event(event_type: str, severity: str, zone: str = "",
               count: int = 0, **metadata) -> dict:
    return {
        "event_id": str(uuid.uuid4()),
        "timestamp": _now_iso(),
        "event_type": event_type,
        "zone": zone,
        "count": count,
        "severity": severity,
        "metadata": metadata,
    }


class AnomalyDetector:
    def __init__(self) -> None:
        self._prev_total = 0
        # zone -> timestamp it last had people (for dead-zone detection)
        self._zone_last_active: Dict[str, float] = {
            z: time.time() for z in config.ZONES
        }
        # loitering ids we've already alerted on (avoid spamming)
        self._loiter_alerted: set = set()

    def check(self, snap: ZoneSnapshot) -> List[dict]:
        events: List[dict] = []
        now = snap.timestamp

        # --- entries / exits -------------------------------------------------
        for tid in snap.entered_ids:
            events.append(make_event("PERSON_ENTERED", "INFO",
                                     count=1, track_id=tid))
        for tid in snap.exited_ids:
            events.append(make_event("PERSON_EXITED", "INFO",
                                     count=1, track_id=tid))
            self._loiter_alerted.discard(tid)

        # --- zone overload ---------------------------------------------------
        for zone, cnt in snap.zone_counts.items():
            if cnt > config.ZONE_OVERLOAD_THRESHOLD:
                events.append(make_event(
                    "ZONE_OVERLOAD", "HIGH", zone=zone, count=cnt,
                    threshold=config.ZONE_OVERLOAD_THRESHOLD))

        # --- crowd spike (sudden Nx jump in total occupancy) -----------------
        if (self._prev_total >= 2
                and snap.total >= self._prev_total * config.CROWD_SPIKE_FACTOR):
            events.append(make_event(
                "ANOMALY_CROWD_SPIKE", "HIGH", count=snap.total,
                previous=self._prev_total, factor=config.CROWD_SPIKE_FACTOR))
        self._prev_total = snap.total

        # --- loitering -------------------------------------------------------
        for tid, (zone, dwell_s) in snap.dwell.items():
            if (zone and dwell_s >= config.LOITERING_SECONDS
                    and tid not in self._loiter_alerted):
                events.append(make_event(
                    "PERSON_LOITERING", "MEDIUM", zone=zone, count=1,
                    track_id=tid, dwell_seconds=round(dwell_s, 1)))
                self._loiter_alerted.add(tid)

        # --- dead zone (expected-active zone empty too long) -----------------
        for zone, cnt in snap.zone_counts.items():
            if cnt > 0:
                self._zone_last_active[zone] = now
                continue
            if not config.ZONES[zone].get("expected_active"):
                continue
            idle = now - self._zone_last_active.get(zone, now)
            if idle >= config.DEAD_ZONE_SECONDS:
                events.append(make_event(
                    "DEAD_ZONE", "MEDIUM", zone=zone, count=0,
                    idle_seconds=round(idle, 1)))
                # reset so we don't fire every frame
                self._zone_last_active[zone] = now

        return events
