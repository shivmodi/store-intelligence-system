"""Multi-object tracking.

Primary implementation uses DeepSORT (`deep-sort-realtime`). If that package
is unavailable, we fall back to a lightweight IoU/centroid tracker so the
pipeline still assigns stable IDs across frames. This keeps the demo working
in constrained environments while preferring the production-grade tracker when
present.
"""
import logging
from typing import Dict, List, Tuple

import numpy as np

import config
from detector import Detection

logger = logging.getLogger("ai.tracker")

# A track is (track_id, x1, y1, x2, y2).
Track = Tuple[int, int, int, int, int]


def _iou(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    if inter == 0:
        return 0.0
    area_a = (ax2 - ax1) * (ay2 - ay1)
    area_b = (bx2 - bx1) * (by2 - by1)
    return inter / float(area_a + area_b - inter)


class _SimpleIoUTracker:
    """Greedy IoU matcher — good enough as a DeepSORT fallback."""

    def __init__(self, max_age: int = 15, iou_threshold: float = 0.3) -> None:
        self.max_age = max_age
        self.iou_threshold = iou_threshold
        self.next_id = 1
        # track_id -> {"bbox": (..), "age": int}
        self.tracks: Dict[int, dict] = {}

    def update(self, detections: List[Detection]) -> List[Track]:
        boxes = [(d[0], d[1], d[2], d[3]) for d in detections]
        assigned: Dict[int, Tuple[int, int, int, int]] = {}
        used_dets = set()

        # Match existing tracks to detections by best IoU.
        for tid, info in self.tracks.items():
            best_iou, best_idx = 0.0, -1
            for idx, box in enumerate(boxes):
                if idx in used_dets:
                    continue
                score = _iou(info["bbox"], box)
                if score > best_iou:
                    best_iou, best_idx = score, idx
            if best_idx >= 0 and best_iou >= self.iou_threshold:
                assigned[tid] = boxes[best_idx]
                used_dets.add(best_idx)

        # Update matched tracks; age unmatched ones.
        for tid in list(self.tracks.keys()):
            if tid in assigned:
                self.tracks[tid]["bbox"] = assigned[tid]
                self.tracks[tid]["age"] = 0
            else:
                self.tracks[tid]["age"] += 1
                if self.tracks[tid]["age"] > self.max_age:
                    del self.tracks[tid]

        # Spawn tracks for unmatched detections.
        for idx, box in enumerate(boxes):
            if idx in used_dets:
                continue
            tid = self.next_id
            self.next_id += 1
            self.tracks[tid] = {"bbox": box, "age": 0}
            assigned[tid] = box

        return [(tid, *bbox) for tid, bbox in assigned.items()
                if self.tracks.get(tid, {}).get("age", 99) == 0]


class PersonTracker:
    """Facade that prefers DeepSORT and falls back to the IoU tracker."""

    def __init__(self) -> None:
        self._deepsort = None
        self._fallback = _SimpleIoUTracker()
        self._init_deepsort()

    def _init_deepsort(self) -> None:
        try:
            from deep_sort_realtime.deepsort_tracker import DeepSort
        except ImportError as exc:
            logger.warning("deep-sort-realtime unavailable (%s); using IoU "
                           "fallback tracker.", exc)
            return
        try:
            self._deepsort = DeepSort(max_age=30, n_init=2)
            logger.info("DeepSORT tracker initialised.")
        except Exception as exc:  # pragma: no cover
            logger.error("DeepSORT init failed: %s; using fallback.", exc)
            self._deepsort = None

    def update(self, detections: List[Detection],
               frame: np.ndarray) -> List[Track]:
        if self._deepsort is None:
            return self._fallback.update(detections)

        # DeepSORT expects ([x, y, w, h], conf, class) tuples.
        ds_input = []
        for (x1, y1, x2, y2, conf) in detections:
            ds_input.append(([x1, y1, x2 - x1, y2 - y1], conf, "person"))

        try:
            tracks = self._deepsort.update_tracks(ds_input, frame=frame)
        except Exception as exc:  # pragma: no cover
            logger.error("DeepSORT update failed: %s; falling back.", exc)
            return self._fallback.update(detections)

        out: List[Track] = []
        for t in tracks:
            if not t.is_confirmed():
                continue
            l, top, r, b = t.to_ltrb()
            out.append((int(t.track_id), int(l), int(top), int(r), int(b)))
        return out
