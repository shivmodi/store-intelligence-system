"""Tracking + lightweight Re-ID for visitor_id assignment.

Within a single camera, people are tracked frame-to-frame by IoU association
(ByteTrack-style greedy matching). Across the entry/exit boundary we need a
*visit-stable* identity so that the same physical person re-entering produces a
REENTRY (not a second ENTRY) — that is the Re-ID problem.

We use a deliberately simple, dependency-free Re-ID: an appearance signature
(coarse RGB colour histogram of the person crop) plus the exit time. When a new
person appears at the entrance we compare their signature to recently-exited
visitors within a time window; a close match reuses that visitor_id and flags a
re-entry. This is the "distance-based / appearance" Re-ID the brief allows, and
it is honest about its failure mode (documented in CHOICES.md): two people with
similar clothing exiting/entering within seconds can be confused — a proper
OSNet embedding would be the upgrade.
"""
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger("pipeline.tracker")

Box = Tuple[int, int, int, int]


def iou(a: Box, b: Box) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1, ix2, iy2 = max(ax1, bx1), max(ay1, by1), min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    if inter == 0:
        return 0.0
    return inter / ((ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - inter)


def color_signature(frame: np.ndarray, box: Box, bins: int = 4) -> np.ndarray:
    """Coarse normalised RGB histogram of the person crop (appearance Re-ID)."""
    x1, y1, x2, y2 = box
    crop = frame[max(0, y1):max(1, y2), max(0, x1):max(1, x2)]
    if crop.size == 0:
        return np.zeros(bins * 3, dtype=np.float32)
    hist = []
    for c in range(3):
        h, _ = np.histogram(crop[:, :, c], bins=bins, range=(0, 256))
        hist.append(h)
    v = np.concatenate(hist).astype(np.float32)
    n = v.sum()
    return v / n if n else v


def _sig_distance(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.linalg.norm(a - b))


@dataclass
class Track:
    track_id: int
    box: Box
    age: int = 0
    signature: Optional[np.ndarray] = None


@dataclass
class _ExitedVisitor:
    visitor_id: str
    signature: np.ndarray
    exit_time: float


class CameraTracker:
    """Per-camera IoU tracker producing stable per-camera track ids."""

    def __init__(self, max_age: int = 15, iou_thr: float = 0.3):
        self.max_age = max_age
        self.iou_thr = iou_thr
        self.next_id = 1
        self.tracks: Dict[int, Track] = {}

    def update(self, boxes: List[Box], frame: np.ndarray) -> List[Track]:
        used = set()
        for tid, tr in list(self.tracks.items()):
            best, best_iou = -1, 0.0
            for i, b in enumerate(boxes):
                if i in used:
                    continue
                s = iou(tr.box, b)
                if s > best_iou:
                    best, best_iou = i, s
            if best >= 0 and best_iou >= self.iou_thr:
                tr.box = boxes[best]
                tr.age = 0
                tr.signature = color_signature(frame, boxes[best])
                used.add(best)
            else:
                tr.age += 1
                if tr.age > self.max_age:
                    del self.tracks[tid]
        out = []
        for i, b in enumerate(boxes):
            if i in used:
                continue
            tid = self.next_id
            self.next_id += 1
            self.tracks[tid] = Track(tid, b, 0, color_signature(frame, b))
        return [t for t in self.tracks.values() if t.age == 0]


class VisitorRegistry:
    """Maps per-camera tracks to visit-stable visitor_ids + detects re-entry."""

    def __init__(self, reentry_window_s: float = 600.0, match_thr: float = 0.15):
        self.reentry_window_s = reentry_window_s
        self.match_thr = match_thr
        self._by_track: Dict[Tuple[str, int], str] = {}   # (cam, track_id)->vid
        self._exited: List[_ExitedVisitor] = []
        self._counter = 0

    def _new_vid(self) -> str:
        self._counter += 1
        return f"VIS_{self._counter:06d}"

    def assign(self, camera_id: str, track_id: int,
               signature: np.ndarray, now: float) -> Tuple[str, bool]:
        """Return (visitor_id, is_reentry) for a track seen at the entrance."""
        key = (camera_id, track_id)
        if key in self._by_track:
            return self._by_track[key], False

        # Try to match a recently-exited visitor (re-entry).
        best, best_d = None, self.match_thr
        for ev in self._exited:
            if now - ev.exit_time > self.reentry_window_s:
                continue
            d = _sig_distance(signature, ev.signature)
            if d < best_d:
                best, best_d = ev, d
        if best is not None:
            self._by_track[key] = best.visitor_id
            self._exited.remove(best)
            return best.visitor_id, True

        vid = self._new_vid()
        self._by_track[key] = vid
        return vid, False

    def record_exit(self, camera_id: str, track_id: int,
                    signature: np.ndarray, now: float) -> Optional[str]:
        vid = self._by_track.get((camera_id, track_id))
        if vid is None:
            return None
        self._exited.append(_ExitedVisitor(vid, signature, now))
        return vid
