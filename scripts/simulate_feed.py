"""Generate a synthetic store video file (data/sample_store.mp4).

Useful when you have no real CCTV footage and want to exercise the *real*
detection path (VIDEO_SOURCE=<file>) rather than the in-pipeline synthetic
mode. Note: YOLO is trained on real people, so it may not detect these simple
shapes well — for a guaranteed-populated demo prefer VIDEO_SOURCE=synthetic.
This file is mainly for testing the file-reading / looping code path.

Usage:
    python scripts/simulate_feed.py --out data/sample_store.mp4 --seconds 30
"""
import argparse
import os
import random

import cv2
import numpy as np

W, H, FPS = 640, 480, 20

ZONES = {
    "entrance": (0, 0, 200, 480, (0, 200, 0)),
    "aisle_1": (200, 0, 420, 480, (200, 150, 0)),
    "billing": (420, 240, 640, 480, (0, 120, 255)),
    "aisle_2": (420, 0, 640, 240, (150, 200, 0)),
}


class Person:
    def __init__(self):
        self.x = random.uniform(20, W - 20)
        self.y = random.uniform(20, H - 20)
        self.vx = random.uniform(-2.5, 2.5)
        self.vy = random.uniform(-2.5, 2.5)

    def step(self):
        self.x += self.vx
        self.y += self.vy
        if self.x < 15 or self.x > W - 15:
            self.vx *= -1
        if self.y < 15 or self.y > H - 15:
            self.vy *= -1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/sample_store.mp4")
    ap.add_argument("--seconds", type=int, default=30)
    args = ap.parse_args()

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(args.out, fourcc, FPS, (W, H))

    people = [Person() for _ in range(random.randint(4, 7))]
    total_frames = args.seconds * FPS

    for f in range(total_frames):
        frame = np.full((H, W, 3), 35, dtype=np.uint8)
        for (x1, y1, x2, y2, color) in ZONES.values():
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 1)

        # occasionally add/remove a shopper
        if f % 60 == 0 and random.random() < 0.5 and len(people) < 10:
            people.append(Person())
        if f % 90 == 0 and random.random() < 0.4 and len(people) > 2:
            people.pop()

        for p in people:
            p.step()
            cx, cy = int(p.x), int(p.y)
            cv2.rectangle(frame, (cx - 15, cy - 40), (cx + 15, cy + 40),
                         (200, 200, 200), -1)
            cv2.circle(frame, (cx, cy - 50), 10, (220, 220, 220), -1)

        writer.write(frame)

    writer.release()
    print(f"Wrote {total_frames} frames -> {args.out}")


if __name__ == "__main__":
    main()
