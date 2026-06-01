"""FastAPI application entry point.

Wires routers, CORS, startup/shutdown lifecycle (DB init + Redis consumer),
a health check and the MJPEG frame endpoint used by the dashboard.
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

import config
import redis_client
from database import init_db
from models import HealthResponse
from redis_consumer import start_consumer, stop_consumer
from routers import alerts, analytics, config_routes, occupancy, websocket

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("backend.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Backend starting up...")
    init_db()
    start_consumer()
    yield
    logger.info("Backend shutting down...")
    stop_consumer()


app = FastAPI(
    title="Store Intelligence API",
    description="Real-time retail CCTV analytics: occupancy, alerts, "
                "analytics and event streaming.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(occupancy.router)
app.include_router(alerts.router)
app.include_router(analytics.router)
app.include_router(config_routes.router)
app.include_router(websocket.router)


@app.get("/health", response_model=HealthResponse, tags=["system"])
def health() -> HealthResponse:
    redis_ok = redis_client.ping()
    db_ok = True
    try:
        from sqlalchemy import text
        from database import engine
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    return HealthResponse(
        status="ok" if (redis_ok and db_ok) else "degraded",
        redis=redis_ok,
        database=db_ok,
        camera_online=redis_client.camera_online(),
    )


@app.get("/frame", tags=["system"])
def latest_frame() -> Response:
    """Return the latest annotated frame as a JPEG image."""
    import base64
    b64 = redis_client.get_latest_frame()
    if not b64:
        return Response(status_code=204)
    try:
        data = base64.b64decode(b64)
    except Exception:
        return Response(status_code=204)
    return Response(content=data, media_type="image/jpeg")


@app.get("/", tags=["system"])
def root():
    return {"service": "store-intelligence-api", "docs": "/docs",
            "health": "/health"}
