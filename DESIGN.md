# System Design — AI-Powered Store Intelligence System

This document is the single source of truth for **how the system is designed
and why**. Reading it end-to-end should give you a complete mental model of the
architecture, every component's responsibility, the data that flows between
them, and the engineering trade-offs behind each decision.

---

## 1. Problem statement

Retail stores have CCTV cameras. We need a production-style system that turns
raw video into real-time business intelligence:

- detect and track people across frames,
- map them to store zones and compute occupancy + dwell time,
- detect anomalies (overcrowding, loitering, dead zones, spikes),
- stream and store events,
- expose APIs, and
- render a live operations dashboard.

It is explicitly **not** a "train the best ML model" task. It is a **build a
scalable, end-to-end AI product** task. The grading weight is on architecture,
end-to-end completeness, API quality, documentation, and the demo — with model
accuracy a secondary concern. The design below optimises for exactly that.

### Design goals
1. **End-to-end & runnable** — one command (`docker compose up --build`) brings
   up the whole pipeline with meaningful data, no external footage or GPU.
2. **Event-driven & decoupled** — each stage communicates through a broker, so
   stages scale and fail independently.
3. **Production hygiene** — logging, error handling, health checks, graceful
   degradation, configuration via env, modular code.
4. **Right-sized** — choose the simplest technology that satisfies the
   requirement at the expected scale (a store, not a national network).

---

## 2. High-level architecture

Five independently deployable services, communicating through Redis and
Postgres. No service calls another service's internal code — they integrate
only via the broker (events/state) and the DB (history) and HTTP (frontend).

```
 ┌─────────────┐   detections   ┌─────────────┐   events     ┌───────────────┐
 │  AI SERVICE │ ─────pipeline──▶│    REDIS    │◀────────────▶│    BACKEND     │
 │ detect+track│  occupancy/     │  Streams +  │  consume +   │ FastAPI + WS + │
 │ zones+rules │  frame/heartbeat│  state keys │  live reads  │ consumer thread│
 └─────────────┘ ───────────────▶└─────────────┘              └───────┬───────┘
        ▲                                                  persist /   │ REST + WS
        │ video / webcam / synthetic                       aggregate   ▼
        │                                              ┌──────────┐ ┌─────────────┐
   (input source)                                      │ POSTGRES │ │  DASHBOARD  │
                                                       │ history  │ │  React/nginx│
                                                       └──────────┘ └─────────────┘
```

**Why this shape?** It mirrors how real retail-analytics platforms are built:
a CV edge/worker process, a streaming backbone, a stateless API tier, a
durable store, and a thin presentation layer. Each can be scaled or replaced
without touching the others (e.g. swap Redis Streams → Kafka, or React → mobile).

### The core data flow

```
Video → AI (detect → track → zones → rules) → Events → Redis Stream
   → Backend consumer → PostgreSQL → Analytics APIs → Dashboard
                                   ↘ Redis live keys → WebSocket → Dashboard
```

There are deliberately **two paths** out of the AI service:

- **Hot path (low latency, ephemeral):** current occupancy, the latest
  annotated frame and a heartbeat are written to plain Redis keys. The
  WebSocket and `/occupancy` read these directly — sub-second freshness, no DB
  round-trip.
- **Cold path (durable, analytical):** every event is appended to a Redis
  **Stream**, consumed by the backend into PostgreSQL, where it powers
  historical analytics (trends, peak hours, heatmaps, alert history).

This split is the central design idea: **live UX never waits on the database,
and analytics never lose events**.

---

## 3. Component design

### 3.1 AI service (`ai-service/`)

Responsibility: turn frames into structured events and live state. Runs as a
single long-lived process looping over the video source.

**Pipeline per processed frame** (`main.py`):

```
read frame → (detect) → track → zone analysis → anomaly rules → publish
```

| Module | Responsibility | Key design choice |
|--------|----------------|-------------------|
| `detector.py` | YOLOv8 person detection | `ultralytics` imported **lazily** so synthetic mode runs with zero ML deps |
| `tracker.py`  | Assign stable IDs across frames | DeepSORT preferred; **graceful IoU-tracker fallback** if the package/model is missing |
| `zone_analyzer.py` | Map track centers → zones, track dwell, detect entry/exit | Center-in-rectangle test; per-track state with a "last seen" grace period before counting an exit |
| `anomaly_detector.py` | Apply rules → emit events | Keeps minimal temporal state (previous total, dead-zone timers, loiter set) |
| `event_publisher.py` | Write events/state/frame to Redis | **De-dup + rate limiting** per `(type, zone)` window so spikes don't flood the stream |
| `synthetic_source.py` | Built-in shopper simulator | Returns ground-truth detections **and** a rendered frame so the whole pipeline runs without footage |
| `config.py` | All thresholds & zones, env-driven | Single place to tune behaviour at deploy time |

**Why a synthetic mode at all?** The biggest demo risk is "it doesn't detect
anything." Synthetic mode removes that risk entirely: it injects known
detections (so tracking/zones/anomalies all exercise real code paths) and
renders a frame for the dashboard. It even scripts entries, exits, loitering,
and periodic crowd bursts so every event type fires during a demo. Real video
and webcam paths run the identical downstream pipeline.

**Frame skipping & pacing.** `PROCESS_EVERY_N` drops frames before the
expensive detect/track step to cap CPU on weak hardware or high-FPS sources.
Synthetic mode paces itself to `TARGET_FPS`.

### 3.2 Redis — streaming + live state

Redis plays two roles:

1. **Event backbone** — `XADD store:events` with `MAXLEN ~ 10000` (capped so a
   traffic spike can't exhaust memory). The backend consumes via a **consumer
   group** (`XREADGROUP` + `XACK`) giving **at-least-once** delivery that
   survives backend restarts.
2. **Live state cache** — `store:occupancy` (JSON), `store:latest_frame`
   (base64 JPEG), `store:heartbeat` (timestamp). These are the hot path.

The heartbeat doubles as **liveness**: the backend treats the camera as offline
if no heartbeat arrived within `CAMERA_STALE_SECONDS`.

### 3.3 Backend (`backend/`) — FastAPI

Responsibility: durable persistence + the public API surface.

- **`redis_consumer.py`** — a daemon thread that drains the event stream into
  Postgres. High-severity events also materialise an `Alert` row. A second
  cadence writes an `analytics_snapshots` row every `SNAPSHOT_INTERVAL_SECONDS`
  (the basis for trends/peak-hours). Poison messages are acked-and-dropped so
  the consumer never stalls.
- **`redis_client.py`** — fast live reads (occupancy, frame, camera status)
  used by the REST and WebSocket layers.
- **`routers/`** — one module per concern:
  - `occupancy` → live counts (Redis),
  - `alerts` → list/resolve (Postgres),
  - `analytics` → summary / heatmap / trends / recent events (Postgres + Redis),
  - `config` → live zone overrides (Redis),
  - `websocket` → the live tick stream.
- **`/ws/stream`** tails the Redis stream with `XREAD` and pushes occupancy +
  new events + the latest frame to the browser ~1 Hz. It is fully decoupled
  from the DB-persistence consumer (different concerns, different cadences).

**Why a thread for the consumer instead of a separate process?** At this scale
co-locating keeps deployment simple while still isolating failure (the loop
catches and retries). For higher throughput it lifts cleanly into its own
container/replica because it already uses a named consumer group.

### 3.4 PostgreSQL — durable analytics store

Three tables (see `database.py`):

- `events` — every event; `metadata` is **JSONB** so new event types need no
  migration. Indexed on `timestamp`, `event_type`, `zone`.
- `alerts` — actionable, resolvable subset of events with `is_active`.
- `analytics_snapshots` — periodic occupancy samples for time-series queries.

`pool_pre_ping=True` and a retrying `init_db()` make the backend resilient to
Postgres starting after it / restarting.

### 3.5 Dashboard (`dashboard/`) — React + Vite + Recharts

A single-page app served as static files by nginx. `useWebSocket` maintains an
auto-reconnecting (exponential backoff) socket and exposes the latest tick plus
a rolling event buffer. Components:

- `VideoFeed` — annotated frame (WebSocket base64, polling `/frame` fallback),
- `LiveMetrics` — KPIs + per-zone bars,
- `ZoneHeatmap` — color-coded occupancy grid,
- `AlertPanel` — merges live alert-events with `/alerts` (deduped by id),
- `EventLog` — raw live event ticker (shows the pipeline working),
- `PeakHoursChart` — 24h occupancy trend from `/analytics/trends`.

---

## 4. Key design decisions & trade-offs

### 4.1 Redis Streams over Kafka
**Decision:** Redis Streams as the event backbone.
**Why:** We need durable, replayable, consumer-group semantics — but at
single-store scale, Kafka's operational footprint (ZooKeeper/KRaft, brokers,
partitions, ops burden) is unjustified. Redis Streams give the semantics that
matter here (append-only log, consumer groups, acks, capped length) in one
lightweight container we already use for caching.
**Trade-off:** Lower ceiling on throughput/retention and no multi-partition
parallelism. **Migration path:** the producer/consumer boundary is clean, so
swapping in Kafka later is a localized change (see §7).

### 4.2 FastAPI over Flask/Django/Spring
Async I/O, first-class WebSocket support, Pydantic validation, and auto-
generated OpenAPI docs (`/docs`) — high API quality with low boilerplate, and
Python keeps the stack consistent with the CV service.

### 4.3 YOLOv8n + DeepSORT (with fallback)
YOLOv8 nano is pre-trained on COCO (includes `person`), fast on CPU, and needs
**no training**. DeepSORT is the standard appearance+motion tracker for stable
IDs. The **IoU fallback tracker** is a deliberate resilience choice: the demo
must never hard-fail because a heavy dependency or model weight is unavailable.

### 4.4 Rule-based anomaly detection
Interpretable, deterministic, instantly tunable via thresholds, and trivial to
explain to a non-ML stakeholder — the right altitude for v1. The trade-off is
that fixed thresholds aren't adaptive; §7 outlines the learned-baseline upgrade.

### 4.5 Hardcoded rectangular zones
Zones are config, not ML. Center-in-rectangle is O(1), explainable, and
operator-editable live via `POST /config/zones`. Polygon zones are a drop-in
later enhancement.

### 4.6 Two-path output (hot Redis keys + cold stream)
Covered in §2 — the decision that lets the UI be real-time **and** the
analytics be lossless, without coupling them.

### 4.7 Synthetic-first demo
Treating "no footage / no GPU" as the default rather than an afterthought makes
the system trivially runnable by a reviewer while keeping the real-video path a
one-flag change.

---

## 5. Data & API contracts

### Event schema (the contract between AI service and everything downstream)
```json
{
  "event_id": "uuid",
  "timestamp": "ISO-8601 UTC",
  "event_type": "ZONE_OVERLOAD",
  "zone": "billing",
  "count": 6,
  "severity": "INFO | MEDIUM | HIGH",
  "metadata": { "threshold": 5 }
}
```
`metadata` is open-ended (JSONB in Postgres) so new event types add fields
without migrations.

### Occupancy state (Redis `store:occupancy`)
```json
{ "timestamp": 1730000000.0, "total": 7,
  "zone_counts": {"entrance": 2, "billing": 3, "aisle_1": 2},
  "avg_dwell_seconds": 12.4 }
```

### REST + WebSocket
Full table in [README](README.md#api-reference); live docs at `/docs`. The
WebSocket tick:
```json
{ "type": "tick", "camera_online": true,
  "occupancy": { "total": 7, "zones": {...}, "avg_dwell_seconds": 12.4 },
  "events": [ {<event>}, ... ],
  "frame": "<base64 jpeg>" }
```

---

## 6. Anomaly / event logic (reference)

| Event | Rule | State kept |
|-------|------|------------|
| `PERSON_ENTERED` / `PERSON_EXITED` | New / vanished track id (with grace period) | per-track last-seen |
| `ZONE_OVERLOAD` | `zone_count > ZONE_OVERLOAD_THRESHOLD` | none |
| `PERSON_LOITERING` | same track in same zone `> LOITERING_SECONDS` | per-track dwell + alerted set |
| `DEAD_ZONE` | expected-active zone empty `> DEAD_ZONE_SECONDS` | per-zone last-active timestamp |
| `ANOMALY_CROWD_SPIKE` | `total ≥ prev_total × CROWD_SPIKE_FACTOR` | previous total |
| `CAMERA_DISCONNECT` | no frames `> CAMERA_TIMEOUT_SECONDS` (live source) | last-good-frame time |

All thresholds are env-configurable (`config.py`). Noisy events are de-duped per
`(type, zone)` within `EVENT_DEDUP_SECONDS` before hitting the stream.

---

## 7. Scalability & evolution

**Current target:** one store, one camera, CPU-only, thousands of events/day —
comfortably handled by the chosen stack.

Scaling levers, in order of when you'd reach for them:

1. **More cameras** — add a `camera_id` to events and run one AI-service
   container per stream (or a stream per camera). Backend/DB are already
   multi-source ready; just add the dimension to queries.
2. **Higher event throughput** — Redis Streams handle far more than a store
   needs; if you outgrow it, replace the producer/consumer with **Kafka**
   (partition by `camera_id`) — a localized change thanks to the clean broker
   boundary.
3. **Heavier inference** — move YOLO to GPU (`YOLO_DEVICE=0`), batch frames, or
   run a pool of AI workers pulling frames from a queue.
4. **API scale** — FastAPI is stateless behind the live reads; run N replicas
   behind a load balancer. The consumer scales via additional consumer-group
   members.
5. **Analytics at volume** — partition `events` by time, add a rollup table or
   a TSDB (TimescaleDB) for long-range trends.

---

## 8. Reliability & edge cases

| Concern | Mechanism |
|---------|-----------|
| No footage / bad file | Synthetic fallback; never an empty system |
| End of file | Loop to frame 0 |
| Camera disconnect | `CAMERA_DISCONNECT` event + heartbeat-based offline flag |
| Empty/None frame | Skipped safely |
| FPS variance | `PROCESS_EVERY_N` skipping + synthetic pacing |
| Event floods | Capped stream (`MAXLEN`) + per-(type,zone) rate limiting |
| Redis down | Publisher & client reconnect; API degrades, doesn't crash |
| Postgres down | Live reads still served from Redis; consumer + `init_db` retry; `pool_pre_ping` |
| Duplicate processing | Consumer-group acks; at-least-once with idempotent inserts |
| Poison event | Acked & dropped so the consumer never stalls |
| Startup races | Compose health checks gate dependents; retrying DB init |

---

## 9. Observability & operations

- **Structured logging** across both Python services (named loggers, levels).
- **Health endpoint** (`/health`) reports Redis, Postgres and camera status —
  suitable for a load-balancer/k8s probe.
- **Auto OpenAPI docs** at `/docs` for API discoverability.
- **Config as environment** — every threshold/source is overridable without
  code changes (`.env.example`).

---

## 10. Known limitations

- Rule-based (not learned) anomaly thresholds.
- Single-camera per pipeline; no cross-camera re-identification.
- Synthetic shapes are not real people — use real footage for true accuracy.
- APIs are unauthenticated (demo); add JWT/API keys for production.
- WebSocket frame is base64 over JSON (simple, slightly heavier than a binary
  channel) — fine at demo resolution/FPS.

These are conscious v1 scope cuts; §7 and the README's *Future work* describe
the upgrade path for each.
```
