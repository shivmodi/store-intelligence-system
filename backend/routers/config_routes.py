"""Runtime configuration endpoints.

Zone definitions are published to Redis so the AI service can (optionally)
pick them up without a redeploy. Kept simple: the canonical zones still live
in the AI service config; this lets operators override them live.
"""
import json
import logging

from fastapi import APIRouter, HTTPException

import redis_client
from models import ZoneConfigRequest

logger = logging.getLogger("backend.config")
router = APIRouter(prefix="/config", tags=["config"])

ZONE_OVERRIDE_KEY = "store:zones_override"


@router.get("/zones")
def get_zones():
    client = redis_client.get_client()
    if client is None:
        raise HTTPException(status_code=503, detail="Redis unavailable")
    raw = client.get(ZONE_OVERRIDE_KEY)
    return json.loads(raw) if raw else {"zones": {}, "note": "using AI defaults"}


@router.post("/zones")
def set_zones(req: ZoneConfigRequest):
    client = redis_client.get_client()
    if client is None:
        raise HTTPException(status_code=503, detail="Redis unavailable")
    payload = {name: z.model_dump() for name, z in req.zones.items()}
    client.set(ZONE_OVERRIDE_KEY, json.dumps(payload))
    logger.info("Zone override updated: %s zones", len(payload))
    return {"status": "ok", "zones": payload}
