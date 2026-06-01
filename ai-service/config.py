"""Central configuration for the AI service.

All tunables are read from environment variables so the service can be
reconfigured at deploy time (docker-compose / k8s) without code changes.
"""
import os


def _env(key: str, default: str) -> str:
    return os.getenv(key, default)


def _int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except (TypeError, ValueError):
        return default


def _float(key: str, default: float) -> float:
    try:
        return float(os.getenv(key, str(default)))
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Video input
# ---------------------------------------------------------------------------
# VIDEO_SOURCE can be:
#   - a file path  (e.g. /data/sample_store.mp4)
#   - "0"          (webcam index -> live demo)
#   - "synthetic"  (no real footage needed; internal people simulator)
VIDEO_SOURCE = _env("VIDEO_SOURCE", "synthetic")

# Process only every Nth frame to cap CPU usage on low-end machines / high FPS.
PROCESS_EVERY_N = _int("PROCESS_EVERY_N", 2)

# Target loop FPS for synthetic mode (real video uses its own native FPS).
TARGET_FPS = _int("TARGET_FPS", 15)

# Resolution the pipeline runs at. Frames are resized to this.
FRAME_WIDTH = _int("FRAME_WIDTH", 640)
FRAME_HEIGHT = _int("FRAME_HEIGHT", 480)

# ---------------------------------------------------------------------------
# Detection (YOLOv8)
# ---------------------------------------------------------------------------
YOLO_MODEL = _env("YOLO_MODEL", "yolov8n.pt")   # nano = fast, CPU-friendly
YOLO_CONF = _float("YOLO_CONF", 0.35)
YOLO_DEVICE = _env("YOLO_DEVICE", "cpu")        # "cpu" or "0" for GPU
PERSON_CLASS_ID = 0                              # COCO "person" class

# ---------------------------------------------------------------------------
# Redis
# ---------------------------------------------------------------------------
REDIS_URL = _env("REDIS_URL", "redis://localhost:6379")
EVENT_STREAM = _env("EVENT_STREAM", "store:events")
EVENT_STREAM_MAXLEN = _int("EVENT_STREAM_MAXLEN", 10000)
OCCUPANCY_KEY = _env("OCCUPANCY_KEY", "store:occupancy")
FRAME_KEY = _env("FRAME_KEY", "store:latest_frame")
HEARTBEAT_KEY = _env("HEARTBEAT_KEY", "store:heartbeat")

# ---------------------------------------------------------------------------
# Zones — hardcoded rectangles over the (FRAME_WIDTH x FRAME_HEIGHT) frame.
# A person is "in" a zone if their bbox center falls inside the rectangle.
# ---------------------------------------------------------------------------
ZONES = {
    "entrance": {"x1": 0,   "y1": 0,   "x2": 200, "y2": 480, "expected_active": True},
    "aisle_1":  {"x1": 200, "y1": 0,   "x2": 420, "y2": 480, "expected_active": False},
    "billing":  {"x1": 420, "y1": 240, "x2": 640, "y2": 480, "expected_active": True},
    "aisle_2":  {"x1": 420, "y1": 0,   "x2": 640, "y2": 240, "expected_active": False},
}

# ---------------------------------------------------------------------------
# Anomaly / event thresholds
# ---------------------------------------------------------------------------
ZONE_OVERLOAD_THRESHOLD = _int("ZONE_OVERLOAD_THRESHOLD", 5)   # people in a zone
LOITERING_SECONDS = _int("LOITERING_SECONDS", 30)              # same person same zone
DEAD_ZONE_SECONDS = _int("DEAD_ZONE_SECONDS", 40)             # no one in expected zone
CROWD_SPIKE_FACTOR = _float("CROWD_SPIKE_FACTOR", 2.0)        # sudden NxN jump
CAMERA_TIMEOUT_SECONDS = _int("CAMERA_TIMEOUT_SECONDS", 5)

# De-duplication / rate limiting: at most one event of a (type, zone) per window.
EVENT_DEDUP_SECONDS = _int("EVENT_DEDUP_SECONDS", 10)

# How often (seconds) to push an OCCUPANCY heartbeat regardless of events.
OCCUPANCY_PUBLISH_INTERVAL = _float("OCCUPANCY_PUBLISH_INTERVAL", 1.0)

# JPEG quality for the streamed frame (lower = smaller payload).
JPEG_QUALITY = _int("JPEG_QUALITY", 70)
