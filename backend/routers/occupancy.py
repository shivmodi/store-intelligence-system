"""Live occupancy endpoint — reads straight from Redis for low latency."""
import logging

from fastapi import APIRouter

import redis_client
from models import OccupancyResponse

logger = logging.getLogger("backend.occupancy")
router = APIRouter(tags=["occupancy"])


@router.get("/occupancy", response_model=OccupancyResponse)
def get_occupancy() -> OccupancyResponse:
    occ = redis_client.get_occupancy()
    return OccupancyResponse(
        total=int(occ.get("total", 0)),
        zones=occ.get("zone_counts", {}),
        avg_dwell_seconds=float(occ.get("avg_dwell_seconds", 0.0)),
        camera_online=redis_client.camera_online(),
        timestamp=occ.get("timestamp"),
    )
