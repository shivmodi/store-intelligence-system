"""AI service entry point.

Pipeline per processed frame:
    video/synthetic -> detect -> track -> zone analysis -> anomaly detection
    -> publish (events stream + occupancy key + annotated frame).

Supports three input modes via VIDEO_SOURCE:
    - file path  : real footage, looped, YOLO detection
    - "0"        : webcam, YOLO detection
    - "synthetic": built-in shopper simulator (no ML deps required)

Edge cases handled: camera disconnect, empty/None frames, end-of-file loop,
low FPS pacing, frame skipping, Redis outages (publisher reconnects).
"""
import base64
import logging
import time

import numpy as np

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None

import config
from anomaly_detector import AnomalyDetector, make_event
from detector import PersonDetector
from event_publisher import EventPublisher
from synthetic_source import SyntheticSource
from tracker import PersonTracker
from zone_analyzer import ZoneAnalyzer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("ai.main")

ZONE_COLORS = {
    "entrance": (0, 200, 0),
    "aisle_1": (200, 150, 0),
    "aisle_2": (150, 200, 0),
    "billing": (0, 120, 255),
}


def draw_overlay(frame: np.ndarray, tracks, zone_counts) -> np.ndarray:
    """Draw zone rectangles, counts and person boxes/IDs onto the frame."""
    if cv2 is None:
        return frame
    overlay = frame.copy()
    for name, z in config.ZONES.items():
        color = ZONE_COLORS.get(name, (120, 120, 120))
        cv2.rectangle(overlay, (z["x1"], z["y1"]), (z["x2"], z["y2"]), color, 2)
        label = f"{name}: {zone_counts.get(name, 0)}"
        cv2.putText(overlay, label, (z["x1"] + 5, z["y1"] + 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
    for t in tracks:
        tid, x1, y1, x2, y2 = t
        cv2.rectangle(overlay, (x1, y1), (x2, y2), (255, 255, 255), 2)
        cv2.putText(overlay, f"ID {tid}", (x1, max(0, y1 - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 0), 1, cv2.LINE_AA)
    return overlay


def encode_frame(frame: np.ndarray) -> str:
    if cv2 is None:
        return ""
    ok, buf = cv2.imencode(
        ".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), config.JPEG_QUALITY])
    if not ok:
        return ""
    return base64.b64encode(buf.tobytes()).decode("ascii")


def open_capture():
    """Open a cv2.VideoCapture for file or webcam sources."""
    src = config.VIDEO_SOURCE
    if cv2 is None:
        raise RuntimeError("OpenCV not installed; cannot read video sources.")
    cap = cv2.VideoCapture(int(src) if src.isdigit() else src)
    return cap


def main() -> None:
    logger.info("Starting AI service. VIDEO_SOURCE=%s", config.VIDEO_SOURCE)

    publisher = EventPublisher()
    tracker = PersonTracker()
    analyzer = ZoneAnalyzer()
    anomaly = AnomalyDetector()

    synthetic = config.VIDEO_SOURCE.strip().lower() == "synthetic"
    source = None
    detector = None
    cap = None

    if synthetic:
        source = SyntheticSource()
        logger.info("Running in SYNTHETIC mode (no real footage required).")
    else:
        detector = PersonDetector()
        cap = open_capture()
        if not cap or not cap.isOpened():
            logger.warning("Could not open '%s'; falling back to synthetic.",
                           config.VIDEO_SOURCE)
            synthetic = True
            source = SyntheticSource()

    frame_idx = 0
    last_occupancy_pub = 0.0
    last_good_frame = time.time()
    camera_alerted = False
    frame_interval = 1.0 / max(1, config.TARGET_FPS)

    while True:
        loop_start = time.time()
        detections = []
        frame = None

        # ----- read input -------------------------------------------------
        if synthetic:
            _, frame, detections = source.read()
        else:
            ok, frame = cap.read()
            if not ok or frame is None:
                # End of file -> loop. Webcam failure -> disconnect handling.
                if config.VIDEO_SOURCE.isdigit():
                    if time.time() - last_good_frame > config.CAMERA_TIMEOUT_SECONDS:
                        if not camera_alerted:
                            publisher.publish_events([make_event(
                                "CAMERA_DISCONNECT", "HIGH",
                                reason="no frames from webcam")])
                            camera_alerted = True
                    time.sleep(0.5)
                    continue
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)  # loop the file
                continue
            last_good_frame = time.time()
            camera_alerted = False
            frame = cv2.resize(frame, (config.FRAME_WIDTH, config.FRAME_HEIGHT))

        # ----- frame skipping (CPU control) -------------------------------
        frame_idx += 1
        if frame_idx % config.PROCESS_EVERY_N != 0:
            continue

        # ----- detect (skip for synthetic; detections already provided) ---
        if not synthetic:
            detections = detector.detect(frame)

        # ----- track / analyze / detect anomalies -------------------------
        tracks = tracker.update(detections, frame)
        snap = analyzer.update(tracks)
        events = anomaly.check(snap)

        # ----- publish -----------------------------------------------------
        if events:
            publisher.publish_events(events)

        now = time.time()
        if now - last_occupancy_pub >= config.OCCUPANCY_PUBLISH_INTERVAL:
            dwell_values = [d for (_, d) in snap.dwell.values()]
            avg_dwell = sum(dwell_values) / len(dwell_values) if dwell_values else 0.0
            publisher.publish_occupancy(snap.total, snap.zone_counts, avg_dwell)
            annotated = draw_overlay(frame, tracks, snap.zone_counts)
            b64 = encode_frame(annotated)
            if b64:
                publisher.publish_frame(b64)
            last_occupancy_pub = now

        # ----- pace the loop ----------------------------------------------
        elapsed = time.time() - loop_start
        if synthetic and elapsed < frame_interval:
            time.sleep(frame_interval - elapsed)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logger.info("AI service stopped.")
