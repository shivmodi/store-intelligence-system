# Project Guide - Store Intelligence System

This guide explains the whole project in plain terms: what the challenge asks,
what this repo implements, where data goes, how each component works, how to run
real CCTV mode, and how to interpret the output.

## 1. What The Problem Statement Asked

The challenge is end-to-end:

```text
Raw CCTV clips -> Detection Layer -> Event Stream -> Intelligence API -> Live Dashboard
```

The input dataset contains:

- CCTV clips: entry/exit camera, main floor camera, billing camera
- store layout plan: zones, camera coverage, open hours
- `pos_transactions.csv`: `store_id, transaction_id, timestamp, basket_value_inr`
- `sample_events.jsonl`: sample event schema
- `assertions.py`: example API checks

The output must include:

- working containerised API
- detection pipeline that emits structured JSONL events
- event log file in JSONL format
- `README.md`
- `DESIGN.md` with an `AI-Assisted Decisions` section
- `CHOICES.md` covering model selection, event schema, API architecture
- tests and production behaviour
- dashboard or terminal live metric display

## 2. What This Repo Implements

### Part A - Detection Pipeline

Files:

```text
pipeline/run.py       CLI entrypoint
pipeline/synthetic.py demo generator, no videos needed
pipeline/detect.py    real CCTV YOLO/OpenCV pipeline
pipeline/tracker.py   IoU tracking + simple appearance Re-ID
pipeline/emit.py      writes JSONL and POSTs to API in batches
```

Real CCTV mode:

```text
MP4 clip -> OpenCV frames -> YOLOv8 person boxes -> tracker -> zone lookup
         -> ENTRY / ZONE_ENTER / ZONE_DWELL / BILLING_QUEUE_JOIN events
```

Synthetic mode:

```text
POS rows -> realistic POS-aligned visitors -> schema-correct events
```

Synthetic mode is useful for API/dashboard demo and deterministic assertions.
Real CCTV mode is the challenge-relevant path.

### Part B - Intelligence API

Files:

```text
app/main.py         FastAPI routes and startup
app/models.py       Pydantic event and response schemas
app/db.py           SQLAlchemy event table
app/ingestion.py    validate, deduplicate, persist
app/sessions.py     rebuild visitor sessions and POS conversion
app/metrics.py      /metrics
app/funnel.py       /funnel
app/heatmap.py      /heatmap
app/anomalies.py    /anomalies
app/health.py       /health
app/logging_mw.py   structured request logs
```

The API computes live from the `events` table. It does not use precomputed
rollups, so metrics change when new events are ingested.

### Part C - Production Readiness

Implemented:

- `docker compose up --build` starts the system
- structured request logs include trace id, store id, endpoint, latency, event count, status
- `POST /events/ingest` is idempotent by `event_id`
- malformed events are rejected individually
- database errors return structured 503 responses
- tests cover the challenge edge cases

### Part D - AI Engineering

Implemented:

- `DESIGN.md` explains architecture and AI-assisted decisions
- `CHOICES.md` covers detection model, event schema, and API architecture
- tests include prompt/change blocks

### Part E - Dashboard

Files:

```text
dashboard/src/App.jsx
dashboard/src/api.js
dashboard/src/components/*
```

Dashboard URL:

```text
http://localhost:3000
```

It polls:

```text
/stores/{store_id}/metrics
/stores/{store_id}/funnel
/stores/{store_id}/heatmap
/stores/{store_id}/anomalies
```

The dashboard now has a store selector. If Store 1 real-video data was ingested,
select `ST1007`. If synthetic/demo Store 2 data was ingested, select `ST1008`.

## 3. Data Files And Where They Go

Current local dataset layout:

```text
data/
  store_layout.json
  pos_transactions.csv
  staff_roster.json
  sample_events.jsonl
  store1_video_medium_events.jsonl
  Store 1/
    CAM 1 - zone.mp4
    CAM 2 - zone.mp4
    CAM 3 - entry.mp4
    CAM 5 - billing.mp4
    Store 1 - layout.png
  Store 2/
    entry 1.mp4
    entry 2.mp4
    zone.mp4
    billing_area.mp4
    Store 2 - layout.png
```

Logical store ids:

```text
Store 1 folder -> ST1007
Store 2 folder -> ST1008
```

Docker mounts local `data/` as `/data` inside containers:

```text
local:     data/Store 1
container: /data/Store 1
```

That is why Docker commands use `/data/...` paths.

## 4. Layout PNG vs store_layout.json

The problem statement mentions a store layout plan / `store_layout.json`. If the
dataset gives a PNG, treat it as visual reference.

The code does not read PNG directly.

The code reads:

```text
data/store_layout.json
```

That JSON must define:

- store id
- camera ids
- filename keywords for each camera
- video frame width/height/fps hints
- zone ids
- zone bounding boxes in video pixel coordinates
- which zone is entry threshold
- which zone is billing
- open hours
- optional staff roster

Example:

```json
{
  "store_id": "ST1007",
  "cameras": [
    {
      "camera_id": "CAM_ENTRY_01",
      "clip_keywords": ["entry", "cam 3"],
      "width": 1920,
      "height": 1080,
      "fps": 30
    }
  ],
  "zones": [
    {
      "zone_id": "ENTRANCE",
      "camera_id": "CAM_ENTRY_01",
      "bbox": [0, 0, 1920, 350],
      "is_entry_threshold": true,
      "is_billing": false,
      "sku_zone": null
    }
  ]
}
```

To improve real-video accuracy, pause a video frame, take a screenshot, inspect
pixel coordinates, and tune the bboxes in `store_layout.json`.

## 5. Store And Camera Count

The problem statement says the dataset is normally 5 stores, 3 angles each:

- entry/exit
- main floor
- billing

That is not a code restriction. This repo supports multiple stores and any number
of cameras as long as `store_layout.json` defines them.

Your current project has 2 store folders:

```text
ST1007: Store 1, 4 cameras
ST1008: Store 2, 4 cameras
```

If a reviewer adds another store:

1. Put videos under `data/Store X/`
2. Add store entry to `data/store_layout.json`
3. Add matching POS rows to `data/pos_transactions.csv`
4. Run `pipeline-video --store-id <new_store_id> --clips "/data/Store X"`

## 6. How To Run

### Synthetic demo

```powershell
docker compose down -v --remove-orphans
docker compose up --build
```

This starts postgres, API, synthetic pipeline, and dashboard. The synthetic
pipeline generates `data/sample_events.jsonl` and ingests it.

Use this when you need a clean API/dashboard demo.

### Real-video infrastructure

```powershell
docker compose up --build -d postgres api dashboard
```

This starts only the backend/database/dashboard. Then run video detection as a
separate one-shot job.

### Real-video Store 1 fast test, no API ingest

```powershell
docker compose run --rm `
  -e PROCESS_EVERY_N=30 `
  -e MAX_FRAMES_PER_CLIP=1200 `
  -e PROGRESS_EVERY_FRAMES=300 `
  pipeline-video `
  --store-id ST1007 `
  --clips "/data/Store 1" `
  --layout /data/store_layout.json `
  --pos /data/pos_transactions.csv `
  --out /data/store1_video_medium_events.jsonl `
  --api-url http://api:8000 `
  --no-ingest
```

Use this to create the JSONL event log without changing the API database.

### Real-video Store 1 with API ingest

```powershell
docker compose run --rm `
  -e PROCESS_EVERY_N=30 `
  -e MAX_FRAMES_PER_CLIP=1200 `
  -e PROGRESS_EVERY_FRAMES=300 `
  pipeline-video `
  --store-id ST1007 `
  --clips "/data/Store 1" `
  --layout /data/store_layout.json `
  --pos /data/pos_transactions.csv `
  --out /data/store1_video_events.jsonl `
  --api-url http://api:8000
```

### Real-video Store 2 with API ingest

```powershell
docker compose run --rm `
  -e PROCESS_EVERY_N=30 `
  -e MAX_FRAMES_PER_CLIP=1200 `
  -e PROGRESS_EVERY_FRAMES=300 `
  pipeline-video `
  --store-id ST1008 `
  --clips "/data/Store 2" `
  --layout /data/store_layout.json `
  --pos /data/pos_transactions.csv `
  --out /data/store2_video_events.jsonl `
  --api-url http://api:8000
```

## 7. What The Video Command Means

```text
docker compose run --rm
```

Runs a temporary container and removes it after completion.

```text
-e PROCESS_EVERY_N=30
```

Process every 30th frame. On 30 fps video, this is roughly 1 analyzed frame per
second. Lower values are more accurate but slower.

```text
-e MAX_FRAMES_PER_CLIP=1200
```

Stop each clip after 1200 frames. This is roughly 40 seconds for 30 fps and 48
seconds for 25 fps. Use `0` or omit it for full clip processing.

```text
-e PROGRESS_EVERY_FRAMES=300
```

Print progress every 300 frames.

```text
pipeline-video
```

The Docker service with OpenCV, Ultralytics, YOLO, and Torch installed. Do not
use the lightweight `pipeline` service for real CCTV mode.

```text
--store-id ST1007
```

Every emitted event gets `store_id=ST1007`.

```text
--clips "/data/Store 1"
```

Input folder inside the Docker container.

```text
--layout /data/store_layout.json
```

Machine-readable camera/zone definitions.

```text
--pos /data/pos_transactions.csv
```

POS file used to compute conversion and billing abandonment.

```text
--out /data/store1_video_medium_events.jsonl
```

Output event log file.

```text
--api-url http://api:8000
```

API address from inside Docker. `api` is the Compose service name.

```text
--no-ingest
```

Write JSONL only. Remove this flag when you want events POSTed into the API.

## 8. How To Interpret Your Current Store 1 Output

Your Store 1 medium run generated:

```text
80 events -> data/store1_video_medium_events.jsonl
```

Counts you observed:

```text
ENTRY = 6
ZONE_ENTER = 51
ZONE_DWELL = 7
BILLING_QUEUE_JOIN = run the count command again cleanly
```

Meaning:

- `ENTRY > 0`: entry camera produced visitor entries
- `ZONE_ENTER > 0`: floor/zone cameras produced movement events
- `ZONE_DWELL > 0`: at least some visitors stayed in a zone for 30+ seconds
- `BILLING_QUEUE_JOIN > 0`: billing camera produced queue events

The `Measure-Object` output only needs `Count`. Other fields are blank because
PowerShell is counting matching text lines, not numeric values.

Correct billing count command:

```powershell
Select-String '"event_type": "BILLING_QUEUE_JOIN"' data\store1_video_medium_events.jsonl | Measure-Object
```

Your API output for ST1007:

```json
{
  "unique_visitors": 51,
  "converted_visitors": 0,
  "conversion_rate": 0.0,
  "current_queue_depth": 11,
  "total_transactions": 0
}
```

This is internally consistent because `pos_transactions.csv` currently has no
ST1007 transactions. No POS rows means:

```text
total_transactions = 0
converted_visitors = 0
conversion_rate = 0.0
```

The heatmap is useful because it shows real zone activity for ST1007.

The funnel is forced to be monotonic (`Entry >= Zone Visit >= Billing Queue >=
Purchase`) so noisy billing-camera-only detections cannot produce negative
drop-off percentages. For cleaner stage counts, process longer clips and tune
zone bboxes.

## 9. Staff Handling

The problem statement requires staff exclusion.

This repo supports it at two levels:

1. Event schema has `is_staff`
2. API excludes `is_staff=true` sessions from customer metrics

For synthetic events, staff cases are generated directly.

For real video, staff classification is approximate. The implementation uses a
lightweight heuristic based on repeated movement/long dwell and any available
staff roster. This is defensible for the challenge, but if asked in follow-up,
be honest: uniform-level staff recognition would need a stronger classifier or a
small labeled sample.

## 10. API Endpoints

### `POST /events/ingest`

Input:

```json
{"events": [ ... ]}
```

Behaviour:

- max 500 events per batch
- validates each event independently
- deduplicates by `event_id`
- stores accepted rows
- reports rejected rows without crashing

### `GET /stores/{id}/metrics`

Returns:

- unique visitors
- converted visitors
- conversion rate
- average dwell per zone
- current queue depth
- abandonment rate
- transaction count
- open/closed flag

### `GET /stores/{id}/funnel`

Returns:

```text
Entry -> Zone Visit -> Billing Queue -> Purchase
```

The unit is session/visitor, not raw events.

### `GET /stores/{id}/heatmap`

Returns zone visit frequency, average dwell, and normalized 0-100 score.

### `GET /stores/{id}/anomalies`

Detects:

- billing queue spike
- conversion drop
- dead zone

### `GET /health`

Returns database status and last event timestamp per store. A store is stale if
last event lag is more than 10 minutes from the real wall clock.

## 11. How To Verify Correctness

There are three levels.

### Level 1: System correctness

```powershell
curl.exe http://localhost:8000/health
curl.exe http://localhost:8000/stores/ST1007/metrics
```

Expected:

- status 200
- valid JSON
- no 5xx
- database true

### Level 2: Event correctness

Check the JSONL event file:

```powershell
Get-Content data\store1_video_medium_events.jsonl -TotalCount 3
```

Every line should be valid JSON with:

```text
event_id, store_id, camera_id, visitor_id, event_type, timestamp,
zone_id, dwell_ms, is_staff, confidence, metadata
```

### Level 3: CV accuracy

There is no ground truth file locally. So verify manually:

1. Watch first 40 seconds of `CAM 3 - entry.mp4`
2. Count visible people crossing entry
3. Compare with `ENTRY` count
4. Watch billing clip
5. Compare visible queue with `BILLING_QUEUE_JOIN` / queue depth

The challenge evaluator may have hidden ground truth; local manual verification
is the best available sanity check.

## 12. What To Push

Push:

- source code: `app/`, `pipeline/`, `dashboard/`, `scripts/`, `tests/`
- docs: `README.md`, `DESIGN.md`, `CHOICES.md`, `PROJECT_GUIDE.md`
- config: `docker-compose.yml`, `pytest.ini`, `.env.example`, `.gitignore`
- standard data: `data/store_layout.json`, `data/pos_transactions.csv`, `data/staff_roster.json`
- event logs: `data/sample_events.jsonl`, `data/store1_video_medium_events.jsonl`
- `assertions.py`

Do not push:

- MP4 videos
- raw private challenge CSV exports
- `.venv/`
- Docker volumes/databases
- downloaded YOLO `.pt` weights

The latest email says the event log JSONL is mandatory, so keep at least one
real-video JSONL file committed or attached in the submission.

## 13. Is It Complete?

Strong / complete:

- API endpoints match the problem statement
- Docker Compose works
- synthetic end-to-end demo works
- real-video mode now runs and emits schema events
- dashboard exists and can show selected store
- docs and AI decision files exist
- tests cover production/edge cases

Known limitations:

- real-video accuracy depends on `store_layout.json` bbox tuning
- staff detection in real video is heuristic, not a trained uniform classifier
- Store 1 has no POS rows, so conversion is expected to remain 0
- short partial clips can produce noisy funnel ratios

This is acceptable for submission if documented honestly. For the best final
score, process a longer real-video run and tune the layout boxes before choosing
the event log file you submit.
