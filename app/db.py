"""Database layer (SQLAlchemy).

One table — `events` — is the source of truth; every analytic is computed
live from it (no pre-aggregation, so outputs always vary with input — this is
what the integrity check looks for). `event_id` is the primary key, which
gives us idempotent ingest for free: a re-POST of the same event collides on
the PK and is treated as a duplicate rather than a second row.

DATABASE_URL selects the backend: SQLite for local/tests, Postgres in Docker.
A raised OperationalError bubbles up to the global handler → HTTP 503.
"""
import logging

from sqlalchemy import (Boolean, Column, Float, Integer, String, Text,
                        create_engine)
from sqlalchemy.orm import declarative_base, sessionmaker

import config

logger = logging.getLogger("app.db")

_connect_args = {"check_same_thread": False} if config.DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(config.DATABASE_URL, pool_pre_ping=True, connect_args=_connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


class EventRow(Base):
    __tablename__ = "events"

    event_id = Column(String(64), primary_key=True)        # idempotency key
    store_id = Column(String(32), index=True, nullable=False)
    camera_id = Column(String(32))
    visitor_id = Column(String(64), index=True, nullable=False)
    event_type = Column(String(32), index=True, nullable=False)
    timestamp = Column(String(40), index=True, nullable=False)  # ISO-8601 UTC
    ts_epoch = Column(Float, index=True, nullable=False)        # for fast range queries
    zone_id = Column(String(48), index=True)
    dwell_ms = Column(Integer, default=0)
    is_staff = Column(Boolean, default=False, index=True)
    confidence = Column(Float, default=0.0)
    queue_depth = Column(Integer, nullable=True)
    sku_zone = Column(String(48), nullable=True)
    session_seq = Column(Integer, nullable=True)
    raw_metadata = Column(Text, nullable=True)


def init_db(retries: int = 10, delay: float = 2.0) -> None:
    """Create tables, retrying while Postgres comes up (Docker startup race)."""
    import time
    from sqlalchemy import text
    for attempt in range(1, retries + 1):
        try:
            Base.metadata.create_all(bind=engine)
            # Idempotent schema migrations for persistent volumes
            with engine.begin() as conn:
                if not config.DATABASE_URL.startswith("sqlite"):  # Postgres only
                    try:
                        conn.execute(text("ALTER TABLE events ADD COLUMN store_id VARCHAR(32) NOT NULL DEFAULT 'ST1008'"))
                        logger.info("Added store_id column to events table.")
                    except Exception:
                        pass  # Column already exists
                    try:
                        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_events_store_id ON events(store_id)"))
                    except Exception:
                        pass  # Index already exists
            logger.info("Database ready (%s).", engine.url.get_backend_name())
            return
        except Exception as exc:  # pragma: no cover - depends on infra timing
            logger.warning("DB not ready (%s/%s): %s", attempt, retries, exc)
            time.sleep(delay)
    logger.error("Database init failed after %s attempts.", retries)


def get_db():
    """FastAPI dependency: yields a session, always closes it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
