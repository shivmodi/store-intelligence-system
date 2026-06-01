"""Backend configuration (env-driven)."""
import os


def _int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except (TypeError, ValueError):
        return default


DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg2://admin:password@localhost:5432/store_intel",
)
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")

EVENT_STREAM = os.getenv("EVENT_STREAM", "store:events")
CONSUMER_GROUP = os.getenv("CONSUMER_GROUP", "backend")
CONSUMER_NAME = os.getenv("CONSUMER_NAME", "backend-1")
OCCUPANCY_KEY = os.getenv("OCCUPANCY_KEY", "store:occupancy")
FRAME_KEY = os.getenv("FRAME_KEY", "store:latest_frame")
HEARTBEAT_KEY = os.getenv("HEARTBEAT_KEY", "store:heartbeat")

# Camera is considered offline if no heartbeat within this many seconds.
CAMERA_STALE_SECONDS = _int("CAMERA_STALE_SECONDS", 8)

# How often (seconds) to write an analytics snapshot row.
SNAPSHOT_INTERVAL_SECONDS = _int("SNAPSHOT_INTERVAL_SECONDS", 60)

# Event types that should also be persisted/exposed as actionable alerts.
ALERT_EVENT_TYPES = {
    "ZONE_OVERLOAD",
    "PERSON_LOITERING",
    "DEAD_ZONE",
    "ANOMALY_CROWD_SPIKE",
    "CAMERA_DISCONNECT",
}

CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")
