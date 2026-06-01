"""Synthetic people simulator.

Used when VIDEO_SOURCE=synthetic. Instead of running YOLO on real footage,
this generates a population of simulated shoppers that wander between zones.
It returns BOTH the ground-truth detections (so the rest of the pipeline runs
unchanged) and a rendered frame for the live dashboard. This guarantees the
whole system has meaningful, controllable input without any real CCTV.
"""
import random
from typing import List, Tuple

import numpy as np

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None

import config
from detector import Detection


class _Shopper:
    def __init__(self, w: int, h: int) -> None:
        self.x = random.uniform(20, w - 20)
        self.y = random.uniform(20, h - 20)
        self.vx = random.uniform(-3, 3)
        self.vy = random.uniform(-3, 3)
        self.w = random.randint(28, 40)
        self.h = random.randint(70, 95)
        # occasionally a shopper "loiters" (stands still) to trigger events
        self.loiter_ticks = 0

    def step(self, w: int, h: int) -> None:
        if self.loiter_ticks > 0:
            self.loiter_ticks -= 1
            return
        if random.random() < 0.01:
            self.loiter_ticks = random.randint(60, 200)
            return
        self.x += self.vx
        self.y += self.vy
        if self.x < 10 or self.x > w - 10:
            self.vx *= -1
        if self.y < 10 or self.y > h - 10:
            self.vy *= -1
        self.x = max(10, min(w - 10, self.x))
        self.y = max(10, min(h - 10, self.y))

    def bbox(self) -> Tuple[int, int, int, int]:
        x1 = int(self.x - self.w / 2)
        y1 = int(self.y - self.h / 2)
        return x1, y1, x1 + self.w, y1 + self.h


class SyntheticSource:
    def __init__(self) -> None:
        self.w = config.FRAME_WIDTH
        self.h = config.FRAME_HEIGHT
        n = random.randint(3, 6)
        self.shoppers: List[_Shopper] = [
            _Shopper(self.w, self.h) for _ in range(n)
        ]
        self._tick = 0

    def _maybe_change_population(self) -> None:
        self._tick += 1
        # Occasionally add a shopper (entry) or remove one (exit).
        if random.random() < 0.01 and len(self.shoppers) < 12:
            self.shoppers.append(_Shopper(self.w, self.h))
        if random.random() < 0.008 and len(self.shoppers) > 1:
            self.shoppers.pop(random.randrange(len(self.shoppers)))
        # Every so often, inject a crowd burst near the billing zone.
        if self._tick % 400 == 0:
            for _ in range(random.randint(4, 7)):
                s = _Shopper(self.w, self.h)
                s.x = random.uniform(440, 620)
                s.y = random.uniform(260, 460)
                self.shoppers.append(s)

    def read(self) -> Tuple[bool, np.ndarray, List[Detection]]:
        """Return (ok, frame, detections)."""
        self._maybe_change_population()
        for s in self.shoppers:
            s.step(self.w, self.h)

        detections: List[Detection] = []
        for s in self.shoppers:
            x1, y1, x2, y2 = s.bbox()
            detections.append((x1, y1, x2, y2, 0.95))

        frame = self._render(detections)
        return True, frame, detections

    def _render(self, detections: List[Detection]) -> np.ndarray:
        if cv2 is None:  # pragma: no cover
            return np.zeros((self.h, self.w, 3), dtype=np.uint8)
        frame = np.full((self.h, self.w, 3), 30, dtype=np.uint8)
        for (x1, y1, x2, y2, _) in detections:
            cv2.rectangle(frame, (x1, y1), (x2, y2), (180, 180, 180), -1)
            cv2.circle(frame, ((x1 + x2) // 2, y1 + 10), 8, (200, 200, 200), -1)
        return frame
