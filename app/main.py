"""FastAPI application — the Intelligence API entrypoint.

Wires the event ingest + analytics endpoints, structured logging, CORS, and
graceful degradation (DB errors → HTTP 503 with a structured body, never a raw
stack trace). All analytics are computed live from the events table.
"""
import logging

from fastapi import Body, Depends, FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

import config
import store_data
from anomalies import detect_anomalies
from db import get_db, init_db
from funnel import compute_funnel
from health import compute_health
from heatmap import compute_heatmap
from ingestion import ingest_events
from logging_mw import StructuredLoggingMiddleware
from metrics import compute_metrics
from models import (AnomaliesResponse, FunnelResponse, HealthResponse,
                    HeatmapResponse, IngestResponse, MetricsResponse)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("app.main")

app = FastAPI(
    title="Store Intelligence API",
    description="Offline retail analytics from CCTV-derived events: ingest, "
                "real-time metrics, conversion funnel, heatmap and anomalies.",
    version="2.0.0",
)

app.add_middleware(StructuredLoggingMiddleware)
app.add_middleware(
    CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"],
)


@app.on_event("startup")
def _startup() -> None:
    init_db()
    store_data.load()
    logger.info("Store Intelligence API ready.")


# ----- graceful degradation ------------------------------------------------
@app.exception_handler(OperationalError)
@app.exception_handler(SQLAlchemyError)
async def _db_error_handler(request: Request, exc: Exception):
    trace_id = getattr(request.state, "trace_id", None)
    logger.error("DB error on %s: %s", request.url.path, exc)
    return JSONResponse(
        status_code=503,
        content={"error": "database_unavailable",
                 "detail": "The analytics store is temporarily unavailable.",
                 "trace_id": trace_id},
    )


@app.exception_handler(Exception)
async def _generic_error_handler(request: Request, exc: Exception):
    trace_id = getattr(request.state, "trace_id", None)
    logger.exception("Unhandled error on %s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={"error": "internal_error",
                 "detail": "An unexpected error occurred.",
                 "trace_id": trace_id},
    )


# ----- system endpoints ----------------------------------------------------
@app.get("/", tags=["system"])
def root():
    return {"service": "store-intelligence-api", "docs": "/docs",
            "health": "/health"}


@app.get("/health", response_model=HealthResponse, tags=["system"])
def health(db: Session = Depends(get_db)) -> HealthResponse:
    return compute_health(db)


# ----- ingest --------------------------------------------------------------
@app.post("/events/ingest", response_model=IngestResponse, tags=["ingest"])
def ingest(request: Request, payload=Body(...), db: Session = Depends(get_db)):
    """Accept a batch of events. Body may be a JSON list or {"events": [...]}.

    Validates/deduplicates/persists with partial success — malformed events are
    reported individually and never cause a 5xx.
    """
    if isinstance(payload, dict) and "events" in payload:
        raw_events = payload["events"]
    elif isinstance(payload, list):
        raw_events = payload
    else:
        raw_events = []
    if not isinstance(raw_events, list):
        raw_events = []
    request.state.event_count = len(raw_events)
    return ingest_events(raw_events, db)


# ----- analytics -----------------------------------------------------------
@app.get("/stores/{store_id}/metrics", response_model=MetricsResponse,
         tags=["analytics"])
def metrics(store_id: str,
            window_hours: int = Query(None, ge=1, le=168),
            db: Session = Depends(get_db)) -> MetricsResponse:
    return compute_metrics(db, store_id, window_hours)


@app.get("/stores/{store_id}/funnel", response_model=FunnelResponse,
         tags=["analytics"])
def funnel(store_id: str,
           window_hours: int = Query(None, ge=1, le=168),
           db: Session = Depends(get_db)) -> FunnelResponse:
    return compute_funnel(db, store_id, window_hours)


@app.get("/stores/{store_id}/heatmap", response_model=HeatmapResponse,
         tags=["analytics"])
def heatmap(store_id: str,
            window_hours: int = Query(None, ge=1, le=168),
            db: Session = Depends(get_db)) -> HeatmapResponse:
    return compute_heatmap(db, store_id, window_hours)


@app.get("/stores/{store_id}/anomalies", response_model=AnomaliesResponse,
         tags=["analytics"])
def anomalies(store_id: str, db: Session = Depends(get_db)) -> AnomaliesResponse:
    return detect_anomalies(db, store_id)
