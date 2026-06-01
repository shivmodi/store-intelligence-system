"""Publishes events, occupancy snapshots and frames to Redis.

Events go onto a capped Redis Stream (`store:events`) which the backend
consumes durably. Live occupancy and the latest annotated frame are written
to plain keys for low-latency reads. A de-dup layer rate-limits noisy
(event_type, zone) pairs so spikes don't flood the stream.
"""
import json
import logging
import time
from typing import Dict, List, Optional

import redis

import config

logger = logging.getLogger("ai.publisher")


class EventPublisher:
    def __init__(self) -> None:
        self.client: Optional[redis.Redis] = None
        # (event_type, zone) -> last published monotonic time
        self._last_published: Dict[str, float] = {}
        self._connect()

    def _connect(self) -> None:
        try:
            self.client = redis.Redis.from_url(
                config.REDIS_URL, decode_responses=False)
            self.client.ping()
            logger.info("Connected to Redis at %s", config.REDIS_URL)
        except Exception as exc:
            logger.error("Redis connection failed: %s", exc)
            self.client = None

    def _ensure(self) -> bool:
        if self.client is None:
            self._connect()
        return self.client is not None

    def _allowed(self, event: dict) -> bool:
        """Rate-limit / de-duplicate noisy event types."""
        # Entries/exits are per-person and should never be suppressed.
        if event["event_type"] in ("PERSON_ENTERED", "PERSON_EXITED"):
            return True
        key = f"{event['event_type']}:{event.get('zone', '')}"
        now = time.monotonic()
        last = self._last_published.get(key, 0.0)
        if now - last < config.EVENT_DEDUP_SECONDS:
            return False
        self._last_published[key] = now
        return True

    def publish_events(self, events: List[dict]) -> int:
        if not events or not self._ensure():
            return 0
        published = 0
        for event in events:
            if not self._allowed(event):
                continue
            try:
                self.client.xadd(
                    config.EVENT_STREAM,
                    {"data": json.dumps(event)},
                    maxlen=config.EVENT_STREAM_MAXLEN,
                    approximate=True,
                )
                published += 1
                logger.info("Event %s zone=%s count=%s",
                            event["event_type"], event.get("zone"),
                            event.get("count"))
            except Exception as exc:
                logger.error("Failed to publish event: %s", exc)
                self.client = None
                break
        return published

    def publish_occupancy(self, total: int, zone_counts: Dict[str, int],
                          avg_dwell: float) -> None:
        if not self._ensure():
            return
        payload = {
            "timestamp": time.time(),
            "total": total,
            "zone_counts": zone_counts,
            "avg_dwell_seconds": round(avg_dwell, 1),
        }
        try:
            self.client.set(config.OCCUPANCY_KEY, json.dumps(payload))
            self.client.set(config.HEARTBEAT_KEY, str(time.time()))
        except Exception as exc:
            logger.error("Failed to publish occupancy: %s", exc)
            self.client = None

    def publish_frame(self, jpeg_b64: str) -> None:
        if not self._ensure():
            return
        try:
            self.client.set(config.FRAME_KEY, jpeg_b64)
        except Exception as exc:
            logger.error("Failed to publish frame: %s", exc)
            self.client = None
