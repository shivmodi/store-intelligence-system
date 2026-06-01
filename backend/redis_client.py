"""Shared Redis helpers for the backend.

Live reads (occupancy, latest frame, heartbeat) hit Redis directly so the API
stays fast and degrades gracefully when Postgres is unavailable.
"""
import json
import logging
import time
from typing import Optional

import redis

import config

logger = logging.getLogger("backend.redis")

_client: Optional[redis.Redis] = None


def get_client() -> Optional[redis.Redis]:
    global _client
    if _client is None:
        try:
            _client = redis.Redis.from_url(config.REDIS_URL,
                                           decode_responses=True)
            _client.ping()
        except Exception as exc:
            logger.error("Redis connection failed: %s", exc)
            _client = None
    return _client


def ping() -> bool:
    client = get_client()
    if client is None:
        return False
    try:
        return bool(client.ping())
    except Exception:
        return False


def get_occupancy() -> dict:
    client = get_client()
    default = {"total": 0, "zone_counts": {}, "avg_dwell_seconds": 0.0,
               "timestamp": None}
    if client is None:
        return default
    try:
        raw = client.get(config.OCCUPANCY_KEY)
        return json.loads(raw) if raw else default
    except Exception as exc:
        logger.error("Failed reading occupancy: %s", exc)
        return default


def get_latest_frame() -> Optional[str]:
    client = get_client()
    if client is None:
        return None
    try:
        return client.get(config.FRAME_KEY)
    except Exception:
        return None


def camera_online() -> bool:
    client = get_client()
    if client is None:
        return False
    try:
        hb = client.get(config.HEARTBEAT_KEY)
        if not hb:
            return False
        return (time.time() - float(hb)) <= config.CAMERA_STALE_SECONDS
    except Exception:
        return False
