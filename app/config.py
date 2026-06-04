"""Application configuration (env-driven).

Defaults are chosen so the API runs locally with zero external services
(SQLite + bundled data files). docker-compose overrides DATABASE_URL to point
at Postgres so the 'database unavailable -> 503' degradation story is real.
"""
import os
from pathlib import Path

# Repo root (this file is app/config.py -> parents[1] is the project root).
ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))

# SQLite by default → no infra needed for tests/local. Postgres in Docker.
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'store_intel.db'}")

STORE_LAYOUT_PATH = Path(os.getenv("STORE_LAYOUT_PATH", DATA_DIR / "store_layout.json"))
POS_PATH = Path(os.getenv("POS_PATH", DATA_DIR / "pos_transactions.csv"))

# Business windows / thresholds (all overridable).
METRICS_WINDOW_HOURS = int(os.getenv("METRICS_WINDOW_HOURS", "24"))
POS_CORRELATION_MINUTES = int(os.getenv("POS_CORRELATION_MINUTES", "5"))
DWELL_EVENT_MS = int(os.getenv("DWELL_EVENT_MS", "30000"))      # ZONE_DWELL cadence
HEATMAP_MIN_SESSIONS = int(os.getenv("HEATMAP_MIN_SESSIONS", "20"))

# Anomaly thresholds.
QUEUE_SPIKE_DEPTH = int(os.getenv("QUEUE_SPIKE_DEPTH", "5"))
DEAD_ZONE_MINUTES = int(os.getenv("DEAD_ZONE_MINUTES", "30"))
CONVERSION_DROP_PCT = float(os.getenv("CONVERSION_DROP_PCT", "30"))  # vs 7-day avg
STALE_FEED_MINUTES = int(os.getenv("STALE_FEED_MINUTES", "10"))

INGEST_MAX_BATCH = int(os.getenv("INGEST_MAX_BATCH", "500"))

CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")
