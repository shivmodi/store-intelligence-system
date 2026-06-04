"""Pydantic schemas — the canonical event contract + API response models.

The Event model is the exact schema the detection pipeline must emit and the
API ingests. Validation here is the single enforcement point for schema
compliance (Part A scoring) and ingest correctness (Part B).
"""
from enum import Enum
from typing import Dict, List, Optional

from pydantic import BaseModel, Field, field_validator


class EventType(str, Enum):
    ENTRY = "ENTRY"
    EXIT = "EXIT"
    ZONE_ENTER = "ZONE_ENTER"
    ZONE_EXIT = "ZONE_EXIT"
    ZONE_DWELL = "ZONE_DWELL"
    BILLING_QUEUE_JOIN = "BILLING_QUEUE_JOIN"
    BILLING_QUEUE_ABANDON = "BILLING_QUEUE_ABANDON"
    REENTRY = "REENTRY"


class EventMetadata(BaseModel):
    queue_depth: Optional[int] = None
    sku_zone: Optional[str] = None
    session_seq: Optional[int] = None

    # Allow forward-compatible extra keys without rejecting the event.
    model_config = {"extra": "allow"}


class Event(BaseModel):
    event_id: str = Field(..., description="globally unique uuid-v4")
    store_id: str
    camera_id: str
    visitor_id: str
    event_type: EventType
    timestamp: str = Field(..., description="ISO-8601 UTC")
    zone_id: Optional[str] = None      # null for ENTRY / EXIT
    dwell_ms: int = 0
    is_staff: bool = False
    confidence: float = Field(..., ge=0.0, le=1.0)
    metadata: EventMetadata = Field(default_factory=EventMetadata)

    @field_validator("timestamp")
    @classmethod
    def _check_iso(cls, v: str) -> str:
        from datetime import datetime
        # Accept trailing Z (UTC) which fromisoformat historically rejected.
        try:
            datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"timestamp not ISO-8601: {v}") from exc
        return v


class IngestRequest(BaseModel):
    events: List[Event]


class EventError(BaseModel):
    index: int
    event_id: Optional[str] = None
    error: str


class IngestResponse(BaseModel):
    received: int
    accepted: int
    duplicates: int
    rejected: int
    errors: List[EventError] = []


# ----- Analytics response models -------------------------------------------
class ZoneDwell(BaseModel):
    zone_id: str
    avg_dwell_seconds: float
    visits: int


class MetricsResponse(BaseModel):
    store_id: str
    window_hours: int
    generated_at: str
    unique_visitors: int
    converted_visitors: int
    conversion_rate: float
    avg_dwell_per_zone: List[ZoneDwell]
    current_queue_depth: int
    abandonment_rate: float
    total_transactions: int
    is_open: bool


class FunnelStage(BaseModel):
    stage: str
    count: int
    drop_off_pct_from_prev: float


class FunnelResponse(BaseModel):
    store_id: str
    window_hours: int
    stages: List[FunnelStage]
    overall_conversion_pct: float


class HeatmapCell(BaseModel):
    zone_id: str
    visit_frequency: int
    avg_dwell_seconds: float
    score: float  # normalised 0-100


class HeatmapResponse(BaseModel):
    store_id: str
    window_hours: int
    cells: List[HeatmapCell]
    sessions_in_window: int
    data_confidence: bool


class Anomaly(BaseModel):
    type: str
    severity: str  # INFO | WARN | CRITICAL
    zone_id: Optional[str] = None
    description: str
    suggested_action: str
    detected_at: str


class AnomaliesResponse(BaseModel):
    store_id: str
    anomalies: List[Anomaly]


class StoreFeed(BaseModel):
    store_id: str
    last_event_at: Optional[str]
    lag_seconds: Optional[float]
    stale: bool


class HealthResponse(BaseModel):
    status: str  # ok | degraded
    database: bool
    feeds: List[StoreFeed]
    warnings: List[str] = []
