# 🛒 AI-Powered Store Intelligence System

Real-time retail analytics from CCTV video. The system detects and tracks
people, maps them to store zones, derives live business metrics, detects
anomalies, streams events, persists analytics, and renders everything on a
live dashboard.

```
Video  ──▶  AI (detect + track)  ──▶  Events  ──▶  Stream  ──▶  Analytics  ──▶  Dashboard
```

> **TL;DR — run it:** `docker compose up --build` then open
> **http://localhost:3000**. No real footage or GPU required — the AI service
> runs in built-in **synthetic** mode by default.

---

## Table of contents
- [Quick start](#quick-start)
- [What you get](#what-you-get)
- [Architecture](#architecture)
- [Tech stack & why](#tech-stack--why)
- [Running modes (video source)](#running-modes-video-source)
- [API reference](#api-reference)
- [Event types](#event-types)
- [Configuration](#configuration)
- [Edge cases handled](#edge-cases-handled)
- [Project structure](#project-structure)
- [Local dev (without Docker)](#local-dev-without-docker)
- [Limitations & future work](#limitations--future-work)

---

## Quick start

Requirements: Docker + Docker Compose.

```bash
docker compose up --build
```

| Service       | URL                                |
|---------------|------------------------------------|
| Dashboard     | http://localhost:3000              |
| API + Swagger | http://localhost:8000/docs         |
| Health        | http://localhost:8000/health       |
| Live frame    | http://localhost:8000/frame        |

Within a few seconds the dashboard shows live occupancy, a zone heatmap, an
event stream, alerts, and a 24h trend chart. Anomalies (overload, loitering,
crowd spikes) start firing automatically as the simulated shoppers move.

Stop with `Ctrl+C`; wipe data with `docker compose down -v`.

---

## What you get

- **Detection & tracking** — YOLOv8 person detection + DeepSORT tracking (with
  an IoU-tracker fallback), assigning stable IDs across frames.
- **Zone analytics** — configurable rectangular zones, per-zone counts, dwell
  time per tracked person, entries/exits.
- **Anomaly detection** — 7 rule-based event types (overload, loitering, dead
  zone, crowd spike, entry/exit, camera disconnect).
- **Event streaming** — events flow over **Redis Streams**, consumed durably
  into **PostgreSQL** via a consumer group.
- **Real-time APIs** — FastAPI with live occupancy, alerts, analytics summary,
  heatmap, trends, recent events, and a WebSocket stream.
- **Live dashboard** — React + Recharts: annotated video feed, KPIs, heatmap,
  live event ticker, alerts panel, traffic trends.
- **One-command deploy** — full `docker compose up --build`.

---

## Architecture

```
                          ┌──────────────────────────────────────────────┐
                          │                  AI SERVICE                    │
   Video / Webcam /       │                                                │
   Synthetic   ──────────▶│  read → YOLOv8 detect → DeepSORT track →       │
                          │  zone analysis → anomaly rules                 │
                          │        │                 │           │         │
                          └────────┼─────────────────┼───────────┼─────────┘
                                   │ events          │ occupancy │ frame
                                   ▼                 ▼ (+frame, heartbeat)
                          ┌─────────────────────────────────────────────┐
                          │                    REDIS                      │
                          │  Stream: store:events   Keys: occupancy /     │
                          │  latest_frame / heartbeat                     │
                          └───────┬───────────────────────────┬──────────┘
              consumer group      │                           │ live reads
           (durable, at-least-once)                           │
                          ▼                                    ▼
              ┌────────────────────┐              ┌──────────────────────────┐
              │     POSTGRESQL     │◀─────────────│         BACKEND           │
              │ events / alerts /  │  persist +   │   FastAPI (REST + WS)     │
              │ analytics_snapshots│  aggregate   │   + Redis consumer thread │
              └────────────────────┘              └────────────┬─────────────┘
                                                    REST / WebSocket
                                                               ▼
                                                  ┌──────────────────────────┐
                                                  │   REACT DASHBOARD (nginx) │
                                                  │  feed · metrics · alerts  │
                                                  │  heatmap · trends · events│
                                                  └──────────────────────────┘
```

A deeper explanation of every decision and data flow lives in
**[DESIGN.md](DESIGN.md)**.

---

## Tech stack & why

| Layer      | Choice                          | Why |
|------------|---------------------------------|-----|
| Detection  | **YOLOv8n** (ultralytics)       | Pre-trained on COCO (`person` class), nano = CPU-friendly, no training needed |
| Tracking   | **DeepSORT** (+ IoU fallback)   | Industry-standard multi-object tracking; fallback keeps the demo running anywhere |
| AI service | **Python 3.11**                 | Only practical choice for the CV/ML ecosystem |
| Backend    | **FastAPI + Uvicorn**           | Async, native WebSocket, auto OpenAPI docs, type-safe via Pydantic |
| Streaming  | **Redis Streams**               | Durable consumer groups without Kafka's operational weight — right-sized for this scale |
| Storage    | **PostgreSQL**                  | Reliable relational store; JSONB gives schema flexibility for event metadata |
| Dashboard  | **React + Vite + Recharts**     | Fast DX, standard charts, served as static files by nginx |
| Infra      | **Docker Compose**              | Single command brings up all five services with health-gated startup |

See [DESIGN.md](DESIGN.md) for the full trade-off analysis (e.g. Redis vs Kafka,
rule-based vs ML anomalies, polling vs push).

---

## Running modes (video source)

Set `VIDEO_SOURCE` (env / `.env` / compose):

| Value                    | Behaviour |
|--------------------------|-----------|
| `synthetic` *(default)*  | Built-in shopper simulator — no footage, no ML deps, always populated |
| `/data/sample_store.mp4` | Reads a mounted video file in a loop, runs YOLO+DeepSORT |
| `0`                      | Webcam (live demo) |

Generate a throwaway sample video for the file path:

```bash
python scripts/simulate_feed.py --out data/sample_store.mp4 --seconds 30
```

To enable real YOLO detection in Docker, build the AI image with the full
requirements (heavier image):

```yaml
# docker-compose.yml -> ai-service.build.args
args:
  REQS: requirements.txt
```

---

## API reference

Interactive docs: **http://localhost:8000/docs**

| Method | Path                              | Description |
|--------|-----------------------------------|-------------|
| GET    | `/health`                         | Service + dependency status |
| GET    | `/occupancy`                      | Live total + per-zone counts + camera status |
| GET    | `/alerts?active_only=true`        | Active/recent alerts |
| POST   | `/alerts/{id}/resolve`            | Mark an alert resolved |
| GET    | `/analytics/summary?hours=24`     | Peak hour, dwell, busiest zone, event breakdown |
| GET    | `/analytics/heatmap?hours=24`     | Per-zone current/avg/peak occupancy |
| GET    | `/analytics/trends?hours=24`      | Hourly occupancy + event time series |
| GET    | `/analytics/events?limit=50`      | Recent persisted events |
| GET    | `/config/zones` · POST `/config/zones` | Read / override zone rectangles |
| GET    | `/frame`                          | Latest annotated frame (JPEG) |
| WS     | `/ws/stream`                      | Live ticks: occupancy + events + frame |

Example:

```bash
curl http://localhost:8000/occupancy
# {"total": 7, "zones": {"entrance": 2, "billing": 3, ...},
#  "avg_dwell_seconds": 12.4, "camera_online": true}
```

---

## Event types

```json
{
  "event_id": "uuid",
  "timestamp": "2026-05-30T10:30:00Z",
  "event_type": "ZONE_OVERLOAD",
  "zone": "billing",
  "count": 6,
  "severity": "HIGH",
  "metadata": { "threshold": 5 }
}
```

| Event                  | Severity | Trigger |
|------------------------|----------|---------|
| `PERSON_ENTERED`       | INFO     | A new tracked person appears |
| `PERSON_EXITED`        | INFO     | A tracked person leaves |
| `ZONE_OVERLOAD`        | HIGH     | Zone count exceeds threshold |
| `PERSON_LOITERING`     | MEDIUM   | Same person in a zone > N seconds |
| `DEAD_ZONE`            | MEDIUM   | An expected-active zone empty too long |
| `ANOMALY_CROWD_SPIKE`  | HIGH     | Total count jumps ≥ N× suddenly |
| `CAMERA_DISCONNECT`    | HIGH     | No frames from a live camera within timeout |

---

## Configuration

All tunables are environment variables (see [.env.example](.env.example)).
Key ones:

| Variable                  | Default     | Meaning |
|---------------------------|-------------|---------|
| `VIDEO_SOURCE`            | `synthetic` | Input mode |
| `PROCESS_EVERY_N`         | `2`         | Process every Nth frame (CPU control) |
| `ZONE_OVERLOAD_THRESHOLD` | `5`         | People in a zone before overload fires |
| `LOITERING_SECONDS`       | `30`        | Dwell time before loitering fires |
| `DEAD_ZONE_SECONDS`       | `40`        | Idle time before dead-zone fires |
| `CROWD_SPIKE_FACTOR`      | `2.0`       | Multiplier for crowd-spike detection |
| `EVENT_DEDUP_SECONDS`     | `10`        | Rate-limit window per (type, zone) |

Zones are defined in [ai-service/config.py](ai-service/config.py) and can be
overridden at runtime via `POST /config/zones`.

---

## Edge cases handled

| Case                | Handling |
|---------------------|----------|
| No real footage     | Defaults to synthetic mode; never an empty system |
| Bad/unopenable file | AI service falls back to synthetic and logs it |
| End of video file   | Loops back to frame 0 |
| Camera disconnect   | Emits `CAMERA_DISCONNECT`; backend marks camera offline via heartbeat |
| Empty / None frame  | Skipped safely |
| Low / high FPS      | `PROCESS_EVERY_N` frame skipping + synthetic FPS pacing |
| Duplicate / noisy events | De-dup + rate limiting per (type, zone) window |
| Crowd spikes        | Stream is capped (`MAXLEN`); events rate-limited |
| Redis outage        | Publisher & API reconnect; API degrades gracefully |
| Postgres outage     | Live reads still served from Redis; consumer retries; tables auto-created with retry on startup |
| Poison event        | Acked and dropped so the consumer never stalls |

---

## Project structure

```
store-intelligence-system/
├── docker-compose.yml          # all services, health-gated startup
├── .env.example
├── README.md  ·  DESIGN.md
├── ai-service/                 # detection + tracking + events
│   ├── main.py                 # pipeline orchestrator
│   ├── detector.py             # YOLOv8 wrapper (lazy import)
│   ├── tracker.py              # DeepSORT + IoU fallback
│   ├── zone_analyzer.py        # zones, dwell, entries/exits
│   ├── anomaly_detector.py     # rule-based events
│   ├── event_publisher.py      # Redis stream + state + frame
│   ├── synthetic_source.py     # built-in shopper simulator
│   └── config.py
├── backend/                    # FastAPI
│   ├── main.py                 # app, lifespan, health, /frame
│   ├── database.py             # SQLAlchemy models + init
│   ├── redis_consumer.py       # stream -> Postgres (consumer group)
│   ├── redis_client.py         # live reads
│   ├── models.py               # Pydantic schemas
│   └── routers/                # occupancy · alerts · analytics · config · ws
├── dashboard/                  # React + Vite + Recharts (nginx)
│   └── src/{App.jsx, components/, hooks/}
├── scripts/simulate_feed.py    # generate a sample video file
└── data/                       # mount point for footage
```

---

## Local dev (without Docker)

You still need Redis + Postgres running (e.g. via the compose file for just
those two: `docker compose up redis postgres`).

```bash
# AI service (synthetic mode needs only the minimal deps)
cd ai-service
pip install -r requirements-min.txt
REDIS_URL=redis://localhost:6379 VIDEO_SOURCE=synthetic python main.py

# Backend
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8000

# Dashboard
cd dashboard
npm install
npm run dev   # http://localhost:3000
```

---

## Limitations & future work

- **Rule-based anomalies** — interpretable and fast, but not adaptive. Next:
  learn per-zone/per-hour baselines for statistical anomaly detection.
- **Single camera** — the pipeline is per-stream. Multi-camera would add a
  `camera_id` dimension and a stream per camera (Redis Streams scale to this).
- **No re-identification across cameras** — DeepSORT IDs are per-stream.
- **Synthetic shapes ≠ real people** for YOLO; use real footage for accuracy.
- **Auth** — APIs are open for the demo; add JWT/API keys for production.
- **Scaling** — for very high throughput, swap Redis Streams for Kafka and run
  multiple AI workers behind a frame queue (see DESIGN.md).
```
