"""Zone occupancy + dwell-time analysis.

Maps tracked people to hardcoded zones and maintains per-track dwell time so
downstream logic can reason about loitering, occupancy and entries/exits.
"""
import logging
import time
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

import config
from tracker import Track

logger = logging.getLogger("ai.zones")


def _bbox_center(track: Track) -> Tuple[int, int]:
    _, x1, y1, x2, y2 = track
    return (x1 + x2) // 2, (y1 + y2) // 2


def _in_zone(cx: int, cy: int, zone: dict) -> bool:
    return zone["x1"] <= cx <= zone["x2"] and zone["y1"] <= cy <= zone["y2"]


def zone_of(track: Track) -> str:
    """Return the name of the first zone containing the track center, or ''. """
    cx, cy = _bbox_center(track)
    for name, zone in config.ZONES.items():
        if _in_zone(cx, cy, zone):
            return name
    return ""


@dataclass
class TrackState:
    track_id: int
    zone: str
    zone_entered_at: float
    last_seen: float


@dataclass
class ZoneSnapshot:
    """Result of a single frame's zone analysis."""
    timestamp: float
    total: int
    zone_counts: Dict[str, int]
    # track_id -> (zone, dwell_seconds)
    dwell: Dict[int, Tuple[str, float]]
    entered_ids: List[int] = field(default_factory=list)
    exited_ids: List[int] = field(default_factory=list)


class ZoneAnalyzer:
    def __init__(self) -> None:
        self._states: Dict[int, TrackState] = {}

    def update(self, tracks: List[Track]) -> ZoneSnapshot:
        now = time.time()
        seen_ids = set()
        zone_counts: Dict[str, int] = {z: 0 for z in config.ZONES}
        dwell: Dict[int, Tuple[str, float]] = {}
        entered: List[int] = []

        for track in tracks:
            tid = track[0]
            seen_ids.add(tid)
            current_zone = zone_of(track)
            if current_zone:
                zone_counts[current_zone] += 1

            state = self._states.get(tid)
            if state is None:
                # Brand new person in the store.
                self._states[tid] = TrackState(tid, current_zone, now, now)
                entered.append(tid)
            else:
                if current_zone != state.zone:
                    # Moved to a different zone -> reset dwell timer.
                    state.zone = current_zone
                    state.zone_entered_at = now
                state.last_seen = now

            st = self._states[tid]
            dwell[tid] = (st.zone, now - st.zone_entered_at)

        # Anyone not seen this frame for a while is considered exited.
        exited: List[int] = []
        for tid in list(self._states.keys()):
            if tid not in seen_ids and now - self._states[tid].last_seen > 2.0:
                exited.append(tid)
                del self._states[tid]

        return ZoneSnapshot(
            timestamp=now,
            total=len(seen_ids),
            zone_counts=zone_counts,
            dwell=dwell,
            entered_ids=entered,
            exited_ids=exited,
        )
