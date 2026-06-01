"""Pydantic response/request schemas for the API."""
from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    redis: bool
    database: bool
    camera_online: bool


class OccupancyResponse(BaseModel):
    total: int
    zones: Dict[str, int]
    avg_dwell_seconds: float
    camera_online: bool
    timestamp: Optional[float] = None


class AlertOut(BaseModel):
    id: str
    created_at: datetime
    resolved_at: Optional[datetime] = None
    alert_type: str
    zone: Optional[str] = None
    severity: Optional[str] = None
    description: Optional[str] = None
    is_active: bool

    class Config:
        from_attributes = True


class EventOut(BaseModel):
    id: str
    timestamp: datetime
    event_type: str
    zone: Optional[str] = None
    count: int
    severity: Optional[str] = None
    metadata: Dict = {}

    class Config:
        from_attributes = True


class AnalyticsSummary(BaseModel):
    window_hours: int
    total_events: int
    unique_visitors_estimate: int
    avg_dwell_seconds: float
    peak_hour: Optional[str] = None
    peak_hour_count: int
    busiest_zone: Optional[str] = None
    event_type_breakdown: Dict[str, int]


class HeatmapZone(BaseModel):
    zone: str
    current: int
    avg: float
    peak: int


class HeatmapResponse(BaseModel):
    zones: List[HeatmapZone]


class TrendPoint(BaseModel):
    bucket: str
    total_count: int
    event_count: int


class TrendsResponse(BaseModel):
    window_hours: int
    points: List[TrendPoint]


class ZoneConfig(BaseModel):
    x1: int
    y1: int
    x2: int
    y2: int
    expected_active: bool = False


class ZoneConfigRequest(BaseModel):
    zones: Dict[str, ZoneConfig]
