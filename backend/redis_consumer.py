"""Background consumer: drains the Redis event stream into PostgreSQL.

Runs in a daemon thread started on app startup. Uses a Redis consumer group so
events are processed at-least-once and survive backend restarts. Also writes
periodic analytics snapshots used by the trends/peak-hours endpoints.

Resilience: if Postgres or Redis is briefly unavailable, the loop logs and
retries rather than crashing the API process.
"""
import json
import logging
import threading
import time
from datetime import datetime, timezone

import redis

import config
from database import Alert, AnalyticsSnapshot, Event, SessionLocal
from redis_client import get_occupancy

logger = logging.getLogger("backend.consumer")

_stop = threading.Event()


def _ensure_group(client: redis.Redis) -> None:
    try:
        client.xgroup_create(config.EVENT_STREAM, config.CONSUMER_GROUP,
                             id="0", mkstream=True)
        logger.info("Created consumer group '%s'.", config.CONSUMER_GROUP)
    except redis.ResponseError as exc:
        if "BUSYGROUP" in str(exc):
            logger.info("Consumer group '%s' already exists.",
                        config.CONSUMER_GROUP)
        else:
            raise


def _persist_event(db, event: dict) -> None:
    ts = event.get("timestamp")
    try:
        when = datetime.fromisoformat(ts) if ts else datetime.now(timezone.utc)
    except ValueError:
        when = datetime.now(timezone.utc)

    db.add(Event(
        timestamp=when,
        event_type=event.get("event_type", "UNKNOWN"),
        zone=event.get("zone") or None,
        count=int(event.get("count", 0) or 0),
        severity=event.get("severity"),
        event_metadata=event.get("metadata", {}),
    ))

    if event.get("event_type") in config.ALERT_EVENT_TYPES:
        db.add(Alert(
            created_at=when,
            alert_type=event["event_type"],
            zone=event.get("zone") or None,
            severity=event.get("severity"),
            description=_describe(event),
            is_active=True,
        ))


def _describe(event: dict) -> str:
    et = event.get("event_type")
    zone = event.get("zone", "")
    cnt = event.get("count", 0)
    meta = event.get("metadata", {})
    if et == "ZONE_OVERLOAD":
        return f"Zone '{zone}' overloaded with {cnt} people (threshold {meta.get('threshold')})."
    if et == "PERSON_LOITERING":
        return f"Person loitering in '{zone}' for {meta.get('dwell_seconds')}s."
    if et == "DEAD_ZONE":
        return f"No activity in expected zone '{zone}' for {meta.get('idle_seconds')}s."
    if et == "ANOMALY_CROWD_SPIKE":
        return f"Crowd spike: {meta.get('previous')} -> {cnt} people."
    if et == "CAMERA_DISCONNECT":
        return f"Camera disconnected: {meta.get('reason', 'no frames')}."
    return f"{et} in '{zone}' (count={cnt})."


def _snapshot_loop(client: redis.Redis) -> None:
    """Separate cadence: write an occupancy snapshot every N seconds."""
    last = 0.0
    while not _stop.is_set():
        now = time.time()
        if now - last >= config.SNAPSHOT_INTERVAL_SECONDS:
            occ = get_occupancy()
            try:
                db = SessionLocal()
                db.add(AnalyticsSnapshot(
                    timestamp=datetime.now(timezone.utc),
                    total_count=int(occ.get("total", 0)),
                    zone_counts=occ.get("zone_counts", {}),
                    avg_dwell_time=float(occ.get("avg_dwell_seconds", 0.0)),
                ))
                db.commit()
            except Exception as exc:
                logger.error("Snapshot write failed: %s", exc)
            finally:
                try:
                    db.close()
                except Exception:
                    pass
            last = now
        time.sleep(1.0)


def _consume_loop() -> None:
    while not _stop.is_set():
        try:
            client = redis.Redis.from_url(config.REDIS_URL,
                                          decode_responses=True)
            client.ping()
            _ensure_group(client)
            # Kick off the snapshot loop alongside consumption.
            threading.Thread(target=_snapshot_loop, args=(client,),
                             daemon=True).start()
            break
        except Exception as exc:
            logger.warning("Consumer waiting for Redis: %s", exc)
            time.sleep(3.0)

    while not _stop.is_set():
        try:
            resp = client.xreadgroup(
                config.CONSUMER_GROUP, config.CONSUMER_NAME,
                {config.EVENT_STREAM: ">"}, count=50, block=2000)
            if not resp:
                continue
            db = SessionLocal()
            ack_ids = []
            try:
                for _stream, messages in resp:
                    for msg_id, fields in messages:
                        try:
                            event = json.loads(fields.get("data", "{}"))
                            _persist_event(db, event)
                            ack_ids.append(msg_id)
                        except Exception as exc:
                            logger.error("Bad event %s: %s", msg_id, exc)
                            ack_ids.append(msg_id)  # drop poison message
                db.commit()
                if ack_ids:
                    client.xack(config.EVENT_STREAM, config.CONSUMER_GROUP,
                                *ack_ids)
            finally:
                db.close()
        except Exception as exc:
            logger.error("Consume loop error: %s; retrying.", exc)
            time.sleep(2.0)


def start_consumer() -> None:
    t = threading.Thread(target=_consume_loop, daemon=True, name="redis-consumer")
    t.start()
    logger.info("Redis consumer thread started.")


def stop_consumer() -> None:
    _stop.set()
