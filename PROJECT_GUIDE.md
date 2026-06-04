# PROJECT GUIDE — Store Intelligence System

Everything in one place: what the problem asks, what we built, how every file works,
how to set up real data, and the complete data flow end to end.

Companion docs → [README.md](README.md) (quick start) · [DESIGN.md](DESIGN.md) · [CHOICES.md](CHOICES.md)

---

## 1. The Problem

**Business context.** Apex Retail runs 40 physical stores. Online analytics are mature;
offline stores are a blind spot. Build a system starting from raw CCTV footage that
produces one **North Star metric**:

```
Offline Store Conversion Rate = converted unique visitors ÷ total unique visitors
```

**Pipeline stages (all yours to build):**
```
Raw CCTV ──▶ Detection Layer ──▶ Event Stream ──▶ Intelligence API ──▶ Live Dashboard
```

### What the problem statement gives you (dataset ZIP)
| File | What it is |
|---|---|
| CCTV clips | 3 cameras per store: Entry/Exit · Main floor · Billing area |
| `store_layout.json` | Zone definitions — camera coverage, open hours **(should be JSON, you may get PNG)** |
| `pos_transactions.csv` | POS records: `store_id, transaction_id, timestamp, basket_value_inr` |
| `sample_events.jsonl` | 200 example events in the required schema |
| `assertions.py` | 10 API assertions your system must pass |

### What "converted" means
No customer_id in POS. Correlation by **time + store**: visitor in billing zone within
5 minutes before a transaction = converted. Each transaction converts at most 1 visitor.

---

## 2. Problem Statement Requirements vs What We Built

### Part A — Detection Pipeline (30 pts)
| Requirement | Built | Where |
|---|---|---|
| Detect people in CCTV clips | YOLOv8n, conf ≥ 0.25 | `pipeline/detect.py` |
| Track per-camera movement | IoU greedy matching (ByteTrack-style) | `pipeline/tracker.py` |
| Stable `visitor_id` across frames | `VisitorRegistry` (appearance Re-ID) | `pipeline/tracker.py` |
| Re-entry → `REENTRY` event, same visitor_id | RGB histogram exit gallery | `pipeline/tracker.py` |
| Group entry → N separate `ENTRY` events | Per-box tracking, not per-crossing | `pipeline/detect.py` |
| Staff flagged `is_staff=true`, excluded from metrics | POS roster + behavioural heuristic | `pipeline/detect.py` |
| Partial occlusion → kept with true `confidence` | Low-conf never dropped | `pipeline/detect.py` |
| Empty periods → no crash | API returns zeros | `app/metrics.py` |
| Camera overlap dedup | Registry reconciles by appearance | `pipeline/tracker.py` |
| Synthetic path (no clips) | POS-aligned 561-event generator | `pipeline/synthetic.py` |
| Exact event schema | `event_id, store_id, camera_id, visitor_id, event_type, timestamp, zone_id, dwell_ms, is_staff, confidence, metadata` | `app/models.py` |

### Part B — Intelligence API (35 pts)
| Endpoint | Requirement | Status |
|---|---|---|
| `POST /events/ingest` | ≤500 per call, idempotent by `event_id`, partial success | ✅ |
| `GET /stores/{id}/metrics` | Unique visitors, conversion rate, avg dwell, queue depth, abandonment. Staff excluded. | ✅ |
| `GET /stores/{id}/funnel` | Entry→Zone→Billing→Purchase, session-based (re-entry = 1 visitor) | ✅ |
| `GET /stores/{id}/heatmap` | Zone freq + dwell, normalised 0–100, `data_confidence` flag | ✅ |
| `GET /stores/{id}/anomalies` | Queue spike / conversion drop / dead zone with severity + `suggested_action` | ✅ |
| `GET /health` | DB status, per-store last event, `STALE_FEED` if >10 min lag | ✅ |

### Part C — Production (20 pts)
| Requirement | Status |
|---|---|
| `docker compose up` — one command, no manual steps | ✅ |
| Structured logging: `trace_id, store_id, endpoint, latency_ms, event_count, status_code` | ✅ |
| Idempotent ingest (test verifies re-POST → `duplicates`, not re-insert) | ✅ |
| DB unavailable → HTTP 503 with structured body, no raw stack trace | ✅ |
| Tests >70% coverage (edge cases: empty store, all-staff, zero-purchase, re-entry) | ✅ (~95%) |
| README: 5-command setup + how to run pipeline on clips | ✅ |

### Part D — AI Engineering (15 pts)
| Deliverable | Status |
|---|---|
| `# PROMPT:` / `# CHANGES MADE:` blocks at top of each test file | ✅ |
| `DESIGN.md` with "AI-Assisted Decisions" section (2–3 places) | ✅ |
| `CHOICES.md`: model, schema, API architecture decisions | ✅ |

### Part E — Live Dashboard (bonus +10)
| Requirement | Status |
|---|---|
| At least one metric updating live as events flow | ✅ React dashboard, polls every 3s |
| Web UI (scores higher than terminal) | ✅ http://localhost:3000 |

### Acceptance Gate (must pass all 5)
| Check | Status |
|---|---|
| 1. `docker compose up` starts API | ✅ |
| 2. README explains how to run pipeline on clips | ✅ |
| 3. `POST /events/ingest` accepts without 5xx | ✅ |
| 4. `GET /stores/ST1008/metrics` returns valid JSON | ✅ |
| 5. `DESIGN.md` + `CHOICES.md` exist, >250 words | ✅ |

---

## 3. Architecture

```
        ┌──────────── DETECTION PIPELINE (pipeline/) ───────────┐
        │                                                        │
 CCTV   │  detect.py: YOLOv8 → CameraTracker (IoU)              │
 clips ─┼──▶        → VisitorRegistry (Re-ID, REENTRY)           │
        │           → zone mapping (store_layout.json bboxes)    │
        │           → events                                      │
        │  OR                                                     │
 (none) │  synthetic.py: POS-aligned synthetic events            │
        └─────────────────────┬──────────────────────────────────┘
                               │  emit.py  (batches of ≤500)
                               ▼
                    POST /events/ingest
        ┌──────────── INTELLIGENCE API (app/) ─────────────────────┐
        │ ingestion.py  validate · dedup (event_id PK) · persist    │
        │        ▼                                                   │
        │   PostgreSQL / SQLite  (one `events` table)    ◀── POS    │
        │        ▼             live computation, no cache           │
        │  sessions.py → metrics · funnel · heatmap · anomalies     │
        │  logging_mw.py  (trace_id JSON log per request)           │
        └───────────────────────────┬──────────────────────────────┘
                                    │  REST poll every 3–5s
                                    ▼
                         DASHBOARD (dashboard/)
                   KPIs · Funnel · Heatmap · Anomalies · Dwell
```

---

## 4. File-by-File Reference

### `pipeline/` — Detection layer

| File | Input | Output | Key logic |
|---|---|---|---|
| `run.py` | CLI args `--mode synthetic\|video` | Calls synthetic or detect path | Orchestrator |
| `synthetic.py` | `pos_transactions.csv` | 561 schema-correct events | POS-aligned, all edge cases |
| `detect.py` | MP4 clips + `store_layout.json` | Events list | YOLO → tracker → zones → emit |
| `tracker.py` | Bounding boxes per frame | Stable `visitor_id` | CameraTracker (IoU) + VisitorRegistry (Re-ID) |
| `emit.py` | Events list | JSONL file + HTTP POST | Batches 500 at a time |

### `app/` — Intelligence API

| File | Role |
|---|---|
| `main.py` | FastAPI app: routes, CORS, startup (init_db + load), 503/500 handlers |
| `models.py` | Pydantic: `Event` schema (validation) + all response models |
| `db.py` | SQLAlchemy: `EventRow` table, `event_id` as PK (idempotency) |
| `store_data.py` | Loads `store_layout.json` + `pos_transactions.csv` at startup |
| `ingestion.py` | Validate → dedup → persist, partial success |
| `sessions.py` | `build_window()`: events → per-visitor sessions + POS correlation |
| `metrics.py` | Unique visitors, conversion rate, dwell, queue, abandonment |
| `funnel.py` | Entry→Zone→Billing→Purchase, drop-off % |
| `heatmap.py` | Zone freq + dwell, normalised 0–100 |
| `anomalies.py` | Queue spike / conversion drop / dead zone |
| `health.py` | DB connectivity + per-store last event + STALE_FEED |
| `logging_mw.py` | JSON log per request (trace_id, latency_ms, …) |

### `data/` — Reference data

| File | What it is |
|---|---|
| `store_layout.json` | Zone/camera definitions (supports list for multiple stores) |
| `pos_transactions.csv` | Real POS — `store_id, transaction_id, timestamp, basket_value_inr` |
| `staff_roster.json` | Extracted from POS (if salesperson columns present) |
| `sample_events.jsonl` | Generated example events (561 for demo) |
| `clips/` | CCTV video files per store |

---

## 5. Setting Up with Real Data

### You received a dataset ZIP per store containing:
```
Store 2/
  billing_area.mp4      ← billing counter camera
  entry 1.mp4           ← entry camera 1
  entry 2.mp4           ← entry camera 2
  zone.mp4              ← main floor camera
  store 2 - layout.png  ← store diagram (visual reference only)
```

### Step 1 — Place video files

```
data/clips/
  store2/
    entry_1.mp4           ← rename "entry 1.mp4" (remove space)
    entry_2.mp4           ← rename "entry 2.mp4"
    zone.mp4
    billing_area.mp4
```

**PowerShell rename commands:**
```powershell
$d = "C:\...\data\clips\store2"
New-Item -ItemType Directory $d -Force
Rename-Item "entry 1.mp4" "entry_1.mp4"
Rename-Item "entry 2.mp4" "entry_2.mp4"
```

### Step 2 — Convert POS CSV

```bash
python scripts/prepare_pos.py \
  --raw  data/raw/POS_sample_transactions.csv \
  --out  data/pos_transactions.csv \
  --roster data/staff_roster.json
```

Handles both CSV formats (invoice-level with `invoice_number`, or order-level with `order_id`).

### Step 3 — Create store_layout.json from PNG

The PNG is **visual reference only** — the code needs pixel coordinates in the video frame.

**Process:**
1. Open a video in VLC → Video → Take Snapshot (or pause and screenshot)
2. Open screenshot in Paint / Photoshop
3. Draw rectangles around each store zone, note pixel coordinates (x1, y1, x2, y2)
4. Fill coordinates into `data/store_layout.json`

**Zone types needed:**
- `is_entry_threshold: true` → ENTRY/EXIT events emitted here (use entry cam zones)
- `is_billing: true` → POS correlation happens here (use billing cam zone)
- All others → ZONE_ENTER/EXIT/DWELL events

**No camera count restriction** — the problem mentions 3 cameras as the minimum/standard. You had 4 (2 entry + 1 floor + 1 billing) for Store 2 — that's fine. Just define all 4 in `store_layout.json`.

**Current `store_layout.json`** has approximate bboxes (1920×1080). Adjust after checking actual frame size with:
```python
import cv2
cap = cv2.VideoCapture("data/clips/store2/zone.mp4")
print(cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
```

### Step 4 — Run pipeline on real clips

```bash
# Infrastructure up
docker compose up --build -d postgres api dashboard

# Wait ~30s for API to be healthy, then run detection:
docker compose run -e WITH_VIDEO=1 pipeline \
  python run.py --mode video \
  --clips /data/clips/store2 \
  --layout /data/store_layout.json \
  --pos /data/pos_transactions.csv \
  --api-url http://api:8000

# Check results
curl http://localhost:8000/stores/ST1008/metrics
```

---

## 6. Event Schema

Every event the pipeline emits:

```json
{
  "event_id":   "uuid-v4",             // unique → idempotency key
  "store_id":   "ST1008",              // from store_layout.json
  "camera_id":  "CAM_ENTRY_01",        // which camera
  "visitor_id": "VIS_abc123",          // stable per visit; REENTRY reuses it
  "event_type": "ZONE_DWELL",          // see catalogue
  "timestamp":  "2026-04-10T14:22:10Z",
  "zone_id":    "MAKEUP_ZONE",         // null for ENTRY/EXIT
  "dwell_ms":   8400,
  "is_staff":   false,                 // excluded from customer metrics
  "confidence": 0.91,                  // never suppressed
  "metadata":   { "queue_depth": null, "sku_zone": "makeup", "session_seq": 5 }
}
```

**Event types:** `ENTRY, EXIT, ZONE_ENTER, ZONE_EXIT, ZONE_DWELL` (every 30s), `BILLING_QUEUE_JOIN, BILLING_QUEUE_ABANDON, REENTRY`

---

## 7. How Each API Endpoint Works

### `POST /events/ingest`
```
Input  → {"events": [...]} or bare list, max 500
Steps  → validate each (Pydantic) → check DB duplicates (event_id PK)
         → insert accepted → report malformed individually
Output → {"received":561,"accepted":561,"duplicates":0,"rejected":0}
```

### `GET /stores/{id}/metrics`
```
sessions.py: DB rows → group by visitor_id → VisitorSession objects
             → _correlate_pos(): billing presence 5min before txn = converted
metrics.py:  unique_visitors (staff excluded)
             conversion_rate = converted / unique (0.0 if zero, never null)
             avg_dwell_per_zone, queue_depth, abandonment_rate
```

### `GET /stores/{id}/funnel`
```
Same sessions → count per stage:
  Entry:         entered=True
  Zone Visit:    entered AND visited any non-billing zone
  Billing Queue: joined_billing_queue=True
  Purchase:      converted=True
drop_off_pct_from_prev = (prev - cur) / prev * 100
```

### `GET /stores/{id}/heatmap`
```
Per zone: visit_frequency (count of sessions that visited)
          avg_dwell_seconds (total dwell_ms / visits)
score = 0–100 normalised (0.6×norm_freq + 0.4×norm_dwell)
data_confidence = False if sessions_in_window < 20
```

### `GET /stores/{id}/anomalies`
```
BILLING_QUEUE_SPIKE: queue_depth ≥ 5 (WARN) or ≥ 10 (CRITICAL)
CONVERSION_DROP:     today's rate vs 7-day avg (computed from DB)
DEAD_ZONE:           zone with no visits in last 30 min while store is open
Each has: severity (INFO/WARN/CRITICAL) + suggested_action string
```

### `GET /health`
```
database: can we SELECT 1?
per store: last event timestamp, lag_seconds (real wall clock, not event anchor)
STALE_FEED: lag > 600s → warning
```

---

## 8. Key Design Decisions (summary)

| Decision | Choice | Why |
|---|---|---|
| Detection model | YOLOv8n (CPU-friendly) | Transparency + no GPU needed |
| Re-ID | RGB histogram + exit gallery | No heavy dependencies, documented failure mode |
| Event idempotency | `event_id` = DB primary key | Re-POST collides on PK → duplicate, not 2nd row |
| Analytics window | Anchored to store's latest event | Historical replays work; /health still uses wall clock |
| Storage | PostgreSQL (Docker) / SQLite (local/tests) | Switched by DATABASE_URL |
| Live computation | Per-request GROUP BY, no pre-aggregation | Outputs vary with input (integrity check requirement) |

Full reasoning in [CHOICES.md](CHOICES.md) and [DESIGN.md](DESIGN.md).

---

## 9. Complete End-to-End Flow

```
1. REFERENCE DATA LOADED
   store_layout.json  → zones, cameras, staff roster, open hours
   pos_transactions.csv → 24 real transactions (IST→UTC)

2. DETECTION PIPELINE RUNS
   Video mode:  detect.py → YOLOv8 frames → CameraTracker → VisitorRegistry
                → zone mapping → events (ENTRY/ZONE_ENTER/BILLING_QUEUE_JOIN/…)
   Synthetic:   synthetic.py → POS-aligned 561 events (demo, no clips)

3. EVENTS INGESTED
   emit.py → POST /events/ingest in ≤500 chunks
   ingestion.py → validate → dedup → write to events table

4. ANALYTICS COMPUTED (per request, live)
   sessions.py → events → VisitorSession per visitor_id
              → _correlate_pos() → billing presence + txn time window → converted flag
   metrics/funnel/heatmap/anomalies read sessions, return JSON

5. DASHBOARD SHOWS IT LIVE
   React polls /metrics /funnel /heatmap /anomalies every 3–5s
   Conversion KPI, funnel chart, zone heatmap, anomaly panel update

6. PRODUCTION GUARANTEES
   Every request: JSON log (trace_id, latency_ms, status_code)
   DB error: HTTP 503 structured body (no stack trace)
   Re-POST: safe (idempotent by event_id)
   Tests: ~95% coverage, 20 tests covering all edge cases
```

**Verified:** 561 events over HTTP, 10/10 assertions.py pass, `/metrics` returns
45 unique visitors, 23 converted, conversion rate 0.51 (= 23 real POS transactions).
