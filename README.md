# Store Intelligence System

Containerised CCTV-to-analytics pipeline for the Purplle / HackerEarth Store
Intelligence challenge. It starts from raw store camera clips, emits structured
JSONL events, ingests them into a FastAPI service, and serves live store metrics
on a dashboard.

North Star metric:

```text
Offline Store Conversion Rate = converted unique visitors / total unique visitors
```

Because POS has no customer id, a visitor is counted as converted when that
visitor was in the billing zone within 5 minutes before a POS transaction for
the same store.

## What Is Included

```text
store-intelligence-system/
  app/                 FastAPI Intelligence API
  pipeline/            Synthetic + real-video detection pipeline
  dashboard/           React live dashboard
  data/
    store_layout.json  Machine-readable stores, cameras, zones, bboxes
    pos_transactions.csv
    sample_events.jsonl
    store1_video_medium_events.jsonl  Real-video JSONL event log sample
  tests/               Pytest suite with challenge edge cases
  DESIGN.md            Architecture + AI-Assisted Decisions
  CHOICES.md           Model, schema, and API design decisions
  PROJECT_GUIDE.md     Detailed walkthrough
```

Large/private challenge assets such as MP4 clips and raw exports are ignored by
git. Keep them locally under `data/Store 1`, `data/Store 2`, `data/clips`, or
`data/raw`.

## Reviewer Quick Path

Run the complete demo path first:

```powershell
docker compose up --build
python assertions.py
```

Then open:

```text
Dashboard: http://localhost:3000
API docs:  http://localhost:8000/docs
```

The default path uses synthetic POS-aligned events so the repo runs without
private MP4 files. Real-video mode is documented below and produces the
submission JSONL event log.

Acceptance-gate safety check:

```powershell
curl.exe http://localhost:8000/stores/STORE_BLR_002/metrics
```

Unknown stores return valid zero-metric JSON instead of 404/5xx.

## Quick Start: Synthetic Demo

This is the default one-command demo. It does not require CCTV clips.

```powershell
git clone <repo-url>
cd store-intelligence-system
docker compose up --build
```

What starts:

```text
postgres   database for events
api        FastAPI service on http://localhost:8000
pipeline   synthetic event generator; writes data/sample_events.jsonl and ingests it
dashboard  live UI on http://localhost:3000
```

Then open:

```text
Dashboard: http://localhost:3000
API docs:  http://localhost:8000/docs
```

Optional assertion check:

```powershell
python assertions.py
```

Expected: all 10 example assertions pass when the API is running.

### What synthetic data is used for

Synthetic mode is not the final CCTV accuracy proof. It is a deterministic demo
path for reviewers and tests:

- it creates schema-correct events without needing private MP4 files
- it aligns converting visitors with `data/pos_transactions.csv`
- it exercises staff exclusion, re-entry, group entry, queue buildup, partial
  occlusion, and empty-period handling
- it proves the API, database, dashboard, and assertions work on a clean machine

When you run:

```powershell
docker compose up --build
```

Compose starts the default `pipeline` service, which runs:

```text
python run.py --mode synthetic --store-id ST1008 ...
```

It writes:

```text
data/sample_events.jsonl
```

and POSTs those events to:

```text
POST http://api:8000/events/ingest
```

Real-video mode is separate. It uses `pipeline-video`, not `pipeline`.

## Real CCTV Data Setup

The code does not read the layout PNG directly. The PNG is a visual reference.
The pipeline uses `data/store_layout.json`, where every store has:

- `store_id`
- camera ids and filename keywords
- zone ids
- video-frame bounding boxes `[x1, y1, x2, y2]`
- entry threshold zones
- billing zones
- open hours

Your current local mapping is:

```text
data/Store 1 -> ST1007
  CAM 1 - zone.mp4     -> CAM_ZONE_01
  CAM 2 - zone.mp4     -> CAM_ZONE_02
  CAM 3 - entry.mp4    -> CAM_ENTRY_01
  CAM 5 - billing.mp4  -> CAM_BILLING_01

data/Store 2 -> ST1008
  entry 1.mp4          -> CAM_ENTRY_01
  entry 2.mp4          -> CAM_ENTRY_02
  zone.mp4             -> CAM_FLOOR_01
  billing_area.mp4     -> CAM_BILLING_01
```

There is no hard restriction that a store must have exactly 3 cameras. The
problem statement describes the standard dataset as entry, floor, and billing.
If a store has 4 cameras, define all 4 in `store_layout.json`.

### What to change when adding or replacing videos

If you receive a new store folder, the project does not auto-generate a store id.
Add the store explicitly.

1. Put the videos under `data/`.

   Example:

   ```text
   data/Store 3/
     entry.mp4
     zone.mp4
     billing.mp4
     Store 3 - layout.png
   ```

2. Add a new store block in `data/store_layout.json`.

   Choose a `store_id`, for example:

   ```text
   ST1009
   ```

   Define camera filename keywords so the pipeline can map files to cameras:

   ```json
   {
     "camera_id": "CAM_ENTRY_01",
     "clip_keywords": ["entry", "cam 3"],
     "width": 1920,
     "height": 1080,
     "fps": 30
   }
   ```

   Filename matching is keyword-based. The exact filename does not need to be
   fixed if `clip_keywords` covers it. For example, `CAM 3 - entry.mp4` matches
   `"entry"` or `"cam 3"`.

3. Convert the layout PNG into JSON bboxes.

   The PNG is only a map/reference. The detector needs pixel bboxes in the video
   frame:

   ```json
   {
     "zone_id": "SKINCARE_AREA",
     "camera_id": "CAM_ZONE_01",
     "bbox": [950, 120, 1800, 950],
     "is_entry_threshold": false,
     "is_billing": false,
     "sku_zone": "skin"
   }
   ```

   These labels (`SKINCARE_AREA`, `MAKEUP_AREA`, etc.) come from
   `store_layout.json`. They are not discovered automatically from the PNG.

4. Add matching POS rows to `data/pos_transactions.csv`.

   Required format:

   ```csv
   store_id,transaction_id,timestamp,basket_value_inr
   ST1009,TXN_00001,2026-04-10T10:30:00Z,1240.00
   ```

   If a store has no POS rows, the API still works, but conversion will be `0.0`
   and `total_transactions` will be `0`.

5. Run `pipeline-video` with that store id and folder:

   ```powershell
   docker compose run --rm `
     -e PROCESS_EVERY_N=30 `
     -e MAX_FRAMES_PER_CLIP=1200 `
     -e PROGRESS_EVERY_FRAMES=300 `
     pipeline-video `
     --store-id ST1009 `
     --clips "/data/Store 3" `
     --layout /data/store_layout.json `
     --pos /data/pos_transactions.csv `
     --out /data/store3_video_events.jsonl `
     --api-url http://api:8000
   ```

6. Add the store id to the dashboard options if you want it selectable in the UI.

   Edit `dashboard/src/api.js` or build with:

   ```text
   VITE_STORE_IDS=ST1007,ST1008,ST1009
   ```

   The API itself is not limited to these dashboard options. You can query any
   store id directly with `curl`.

## Run Real Video Mode

Start the API and dashboard first:

```powershell
docker compose up --build -d postgres api dashboard
```

Run a fast Store 1 smoke test without ingesting into the API:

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

Meaning of the speed controls:

```text
PROCESS_EVERY_N=30       Process every 30th frame, roughly 1 frame/sec on 30fps video
MAX_FRAMES_PER_CLIP=1200 Stop each clip after 1200 frames, about 40-48 seconds
PROGRESS_EVERY_FRAMES=300 Print progress every 300 frames
```

Inspect event counts:

```powershell
Select-String '"event_type": "ENTRY"' data\store1_video_medium_events.jsonl | Measure-Object
Select-String '"event_type": "ZONE_ENTER"' data\store1_video_medium_events.jsonl | Measure-Object
Select-String '"event_type": "ZONE_DWELL"' data\store1_video_medium_events.jsonl | Measure-Object
Select-String '"event_type": "BILLING_QUEUE_JOIN"' data\store1_video_medium_events.jsonl | Measure-Object
```

Only `Count` matters in `Measure-Object`; `Average`, `Sum`, `Maximum`, and
`Minimum` are blank because the input is text lines, not numeric values.

Run Store 1 and ingest into the API:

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

Run Store 2 and ingest into the API:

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

## Verify API Results

```powershell
curl.exe http://localhost:8000/stores/ST1007/metrics
curl.exe http://localhost:8000/stores/ST1007/heatmap
curl.exe http://localhost:8000/stores/ST1007/funnel
curl.exe http://localhost:8000/health
```

For Store 1 (`ST1007`), conversion can be `0.0` if `pos_transactions.csv` has no
ST1007 rows. That is expected. You should still see non-zero visitors, zone
visits, heatmap cells, and queue events after ingesting real-video events.

For Store 2 (`ST1008`), conversion depends on whether the POS transaction
timestamps overlap with the video-derived billing-zone events. The synthetic
demo is POS-aligned by design; raw video output may need timestamp/layout tuning
to produce clean conversion numbers.

### How to know whether the real-video output is reasonable

There is no local ground-truth annotation file in this repo. Verify in three
layers:

1. System correctness:

   ```powershell
   curl.exe http://localhost:8000/health
   curl.exe http://localhost:8000/stores/ST1007/metrics
   ```

   Expect HTTP 200 JSON, no 5xx errors.

2. Event-log correctness:

   ```powershell
   Get-Content data\store1_video_medium_events.jsonl -TotalCount 3
   Select-String '"event_type": "ENTRY"' data\store1_video_medium_events.jsonl | Measure-Object
   Select-String '"event_type": "ZONE_DWELL"' data\store1_video_medium_events.jsonl | Measure-Object
   ```

   The JSONL must contain schema fields like `event_id`, `store_id`,
   `camera_id`, `visitor_id`, `event_type`, `timestamp`, `confidence`, and
   `metadata`.

3. CV accuracy sanity check:

   Watch the same time window from the entry/billing clips and manually compare
   approximate visible movement with `ENTRY` and queue events. Counts are
   expected to be approximate because this is tracker/Re-ID output, not face ID.

## Dashboard

Open:

```text
http://localhost:3000
```

The dashboard polls:

```text
/stores/{store_id}/metrics
/stores/{store_id}/funnel
/stores/{store_id}/heatmap
/stores/{store_id}/anomalies
```

Use the store selector to switch between `ST1007` and `ST1008`, or open directly:

```text
http://localhost:3000/?store=ST1007
http://localhost:3000/?store=ST1008
```

If the dashboard shows zeros, first confirm that the same store has data:

```powershell
curl.exe http://localhost:8000/stores/ST1007/metrics
```

If `ST1008` is blank, it means the current database has no ST1008 events. Run
the synthetic pipeline or Store 2 real-video pipeline to populate it.

Synthetic ST1008 demo:

```powershell
docker compose run --rm pipeline
```

Real Store 2:

```powershell
docker compose run --rm pipeline-video --store-id ST1008 --clips "/data/Store 2" --layout /data/store_layout.json --pos /data/pos_transactions.csv --out /data/store2_video_events.jsonl --api-url http://api:8000
```

## Event Log Deliverable

The email specifically asks for an event log file in valid JSONL format. Include
one generated file, for example:

```text
data/store1_video_medium_events.jsonl
```

or, after a full ingest run:

```text
data/store1_video_events.jsonl
data/store2_video_events.jsonl
```

Each line must be one JSON object matching the schema in `sample_events.jsonl`:

```json
{
  "event_id": "uuid-v4",
  "store_id": "ST1007",
  "camera_id": "CAM_ENTRY_01",
  "visitor_id": "VIS_xxx",
  "event_type": "ENTRY",
  "timestamp": "2026-03-03T14:22:10Z",
  "zone_id": null,
  "dwell_ms": 0,
  "is_staff": false,
  "confidence": 0.91,
  "metadata": {
    "queue_depth": null,
    "sku_zone": null,
    "session_seq": 1
  }
}
```

Validate locally:

```powershell
python -m pytest tests
python assertions.py
```

Current validated real-video event log:

```text
data/store1_video_medium_events.jsonl
```

Validation summary from this repo:

```text
events: 80
duplicate event_id: 0
missing required fields: 0
event types: ENTRY, ZONE_ENTER, ZONE_EXIT, ZONE_DWELL, BILLING_QUEUE_JOIN
```

## API Reference

Base URL: `http://localhost:8000`

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/events/ingest` | Ingest <=500 events, validate, deduplicate, partial success |
| GET | `/stores/{id}/metrics` | Visitors, conversion rate, dwell, queue depth, abandonment |
| GET | `/stores/{id}/funnel` | Entry -> Zone Visit -> Billing Queue -> Purchase |
| GET | `/stores/{id}/heatmap` | Zone visits, average dwell, normalized 0-100 score |
| GET | `/stores/{id}/anomalies` | Queue spike, conversion drop, dead zone |
| GET | `/health` | DB health, last event per store, stale feed warnings |

## Tests

```powershell
python -m pytest tests --cov=app
```

The suite covers idempotent ingest, partial success, empty stores, all-staff
events, zero purchases, re-entry funnel deduplication, heatmap confidence,
anomalies, health, and graceful 503 behavior.

## Evaluation Checklist

The challenge/evaluation material focuses on:

- detection event quality: entry/exit count, staff exclusion, re-entry, group
  handling, confidence calibration, schema compliance
- API correctness: ingest, metrics, funnel, heatmap, anomalies, health
- production readiness: Docker Compose, structured logs, idempotency, graceful
  503, tests/coverage, README clarity
- AI engineering: prompt blocks in tests, `DESIGN.md`, `CHOICES.md`
- live dashboard: at least one metric updating from API/event flow
- mandatory event log: valid JSONL following the sample schema

This repo is strongest on the API, schema, production readiness, docs, tests, and
dashboard. Real-video detection is functional and emits valid events, but its
accuracy depends on zone bbox calibration and the lightweight tracker/Re-ID
heuristics. Do not claim the dashboard counts are perfect ground truth; explain
that they are pipeline estimates from YOLO + tracking.

## Stop Or Reset

```powershell
docker compose down
docker compose down -v --remove-orphans
```

Use `down -v` when you want a clean database and fresh metrics.

## Submission Checklist

Commit/include:

- `app/`
- `pipeline/`
- `dashboard/`
- `tests/`
- `scripts/`
- `data/store_layout.json`
- `data/pos_transactions.csv`
- `data/staff_roster.json`
- `data/sample_events.jsonl`
- one real-video event log, such as `data/store1_video_medium_events.jsonl`
- `README.md`
- `DESIGN.md`
- `CHOICES.md`
- `PROJECT_GUIDE.md`
- `docker-compose.yml`
- `assertions.py`

Do not commit:

- MP4 clips
- raw private dataset exports
- `.venv/`
- Docker volumes/databases
- downloaded YOLO weights (`*.pt`)
