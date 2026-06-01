"""Database setup: SQLAlchemy engine, session factory and ORM models.

Tables:
    events              - every event emitted by the AI pipeline
    analytics_snapshots - periodic occupancy snapshots (for trends/peaks)
    alerts              - actionable alerts derived from high-severity events
"""
import logging
import uuid

from sqlalchemy import (Boolean, Column, DateTime, Float, Integer, String,
                        create_engine, func)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import declarative_base, sessionmaker

import config

logger = logging.getLogger("backend.db")

engine = create_engine(
    config.DATABASE_URL,
    pool_pre_ping=True,   # survive DB restarts / dropped connections
    pool_size=5,
    max_overflow=10,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


class Event(Base):
    __tablename__ = "events"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    timestamp = Column(DateTime(timezone=True), nullable=False,
                       server_default=func.now(), index=True)
    event_type = Column(String(50), nullable=False, index=True)
    zone = Column(String(50), index=True)
    count = Column(Integer, default=0)
    severity = Column(String(20))
    event_metadata = Column("metadata", JSONB, default=dict)


class AnalyticsSnapshot(Base):
    __tablename__ = "analytics_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime(timezone=True), nullable=False,
                       server_default=func.now(), index=True)
    total_count = Column(Integer, default=0)
    zone_counts = Column(JSONB, default=dict)
    avg_dwell_time = Column(Float, default=0.0)


class Alert(Base):
    __tablename__ = "alerts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_at = Column(DateTime(timezone=True), nullable=False,
                        server_default=func.now(), index=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    alert_type = Column(String(50), index=True)
    zone = Column(String(50))
    severity = Column(String(20))
    description = Column(String(500))
    is_active = Column(Boolean, default=True, index=True)


def init_db(retries: int = 10, delay: float = 3.0) -> None:
    """Create tables, retrying while Postgres comes up (docker startup race)."""
    import time
    for attempt in range(1, retries + 1):
        try:
            Base.metadata.create_all(bind=engine)
            logger.info("Database initialised.")
            return
        except Exception as exc:
            logger.warning("DB not ready (attempt %s/%s): %s",
                           attempt, retries, exc)
            time.sleep(delay)
    logger.error("Database initialisation failed after %s attempts.", retries)


def get_db():
    """FastAPI dependency that yields a session and always closes it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
