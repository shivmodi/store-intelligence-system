# Store Intelligence System

Turns retail CCTV footage into a live **offline conversion-rate API** — the same funnel analytics an e-commerce site has, applied to a physical store.

```
CCTV clips ──▶ Detection Pipeline ──▶ events ──▶ POST /events/ingest ──▶ Postgres ──▶ Analytics API ──▶ Dashboard
                                                          ▲
                                         pos_transactions.csv  (conversion correlation)
```

---

## Quick Start — Demo Mode (no clips needed)

```bash
git clone <repo-url>
cd store-intelligence-system
docker compose up --build          # starts postgres + api + pipeline (synthetic) + dashboard
# Dashboard  → http://localhost:3000
# API docs   → http://localhost:8000/docs
python assertions.py               # run the 10 example assertions (expect 10/10)
```

The `pipeline` service auto-generates a realistic day of events aligned to the real POS data and ingests them. No CCTV clips required for the demo.

---

## Setting Up with Real Data (CCTV Clips + POS)

### Step 1 — Folder structure

Create one folder per store under `data/`:

```
data/
├── store_layout.json         ← ALL stores in one file (or per-store files merged)
├── pos_transactions.csv      ← ALL stores' POS transactions
└── clips/
    ├── store1/
    │   ├── entry.mp4
    │   ├── zone.mp4
    │   └── billing_area.mp4
    └── store2/
        ├── entry_1.mp4       ← rename from "entry 1.mp4"
        ├── entry_2.mp4       ← rename from "entry 2.mp4"
        ├── zone.mp4
        └── billing_area.mp4
```

**Rename rule for clip files** — the filename must contain one of these keywords:
| Keyword in filename | Maps to camera |
|---|---|
| `billing`, `billing_area`, `cash` | CAM_BILLING_01 |
| `entry 2`, `entry2`, `entry_2` | CAM_ENTRY_02 |
| `entry`, `entry 1`, `entry1` | CAM_ENTRY_01 |
| `zone`, `floor`, `main` | CAM_FLOOR_01 |

### Step 2 — Convert your POS CSV

```bash
python scripts/prepare_pos.py \
  --raw  data/raw/POS_sample_transactions.csv \
  --out  data/pos_transactions.csv \
  --roster data/staff_roster.json
```

Handles both formats automatically (invoice-level or order-level CSV). Outputs one row per unique transaction timestamp, IST → UTC.

### Step 3 — Create store_layout.json from the store layout PNG

The layout PNG is a visual reference. You must create a `store_layout.json` that describes:
- Which zones exist (ENTRANCE, MAKEUP, CASH_COUNTER…)
- Which camera covers each zone
- Where each zone is in the **video frame** (pixel bounding box)

**Quick approach:** Open a video frame in any image editor, draw rectangles around each zone, note the pixel coordinates → fill into the JSON template below.

```json
[
  {
    "store_id": "ST1008",
    "store_name": "Brigade_Bangalore_Store2",
    "open_hours": { "open": "11:00", "close": "22:00", "tz": "Asia/Kolkata" },
    "cameras": [
      { "camera_id": "CAM_ENTRY_01",  "clip_keywords": ["entry 1", "entry_1", "entry1"] },
      { "camera_id": "CAM_ENTRY_02",  "clip_keywords": ["entry 2", "entry_2", "entry2"] },
      { "camera_id": "CAM_FLOOR_01",  "clip_keywords": ["zone", "floor"] },
      { "camera_id": "CAM_BILLING_01","clip_keywords": ["billing", "billing_area"] }
    ],
    "zones": [
      { "zone_id": "ENTRANCE_MAIN",  "camera_id": "CAM_ENTRY_01",  "bbox": [0,0,1920,200], "is_entry_threshold": true,  "is_billing": false, "sku_zone": null },
      { "zone_id": "ENTRANCE_SIDE",  "camera_id": "CAM_ENTRY_02",  "bbox": [0,0,1920,200], "is_entry_threshold": true,  "is_billing": false, "sku_zone": null },
      { "zone_id": "MAKEUP_ZONE",    "camera_id": "CAM_FLOOR_01",  "bbox": [0,0,640,540],  "is_entry_threshold": false, "is_billing": false, "sku_zone": "makeup" },
      { "zone_id": "SKINCARE_ZONE",  "camera_id": "CAM_FLOOR_01",  "bbox": [640,0,1280,540],"is_entry_threshold": false,"is_billing": false, "sku_zone": "skin" },
      { "zone_id": "CASH_COUNTER",   "camera_id": "CAM_BILLING_01","bbox": [0,0,1920,1080],"is_entry_threshold": false, "is_billing": true,  "sku_zone": null }
    ],
    "staff_roster": []
  }
]
```

### Step 4 — Run detection on real clips

```bash
# Option A: Docker (recommended)
docker compose up --build -d postgres api dashboard   # start infrastructure
docker compose run -e WITH_VIDEO=1 pipeline \
  python run.py --mode video \
  --clips /data/clips/store2 \
  --layout /data/store_layout.json \
  --pos /data/pos_transactions.csv \
  --api-url http://api:8000

# Option B: Local Python
pip install ultralytics opencv-python-headless
python pipeline/run.py --mode video \
  --clips data/clips/store2 \
  --layout data/store_layout.json \
  --pos data/pos_transactions.csv \
  --api-url http://localhost:8000
```

Events are written to `data/sample_events.jsonl` and POSTed to the API in real time.

---

## API Reference

Base URL: `http://localhost:8000` · Interactive docs: `/docs`

| Method | Endpoint | Returns |
|---|---|---|
| POST | `/events/ingest` | Ingest ≤500 events. Idempotent by `event_id`. Partial success on malformed. |
| GET | `/stores/{id}/metrics` | `unique_visitors`, **`conversion_rate`**, `avg_dwell_per_zone`, `queue_depth`, `abandonment_rate` |
| GET | `/stores/{id}/funnel` | Entry → Zone Visit → Billing Queue → Purchase, with drop-off % per stage |
| GET | `/stores/{id}/heatmap` | Per-zone `visit_frequency` + `avg_dwell_seconds`, normalised score 0–100 |
| GET | `/stores/{id}/anomalies` | Queue spike / conversion drop / dead zone, with `severity` + `suggested_action` |
| GET | `/health` | DB status, last event per store, `STALE_FEED` warning |

**Example — query Store 2:**
```bash
curl http://localhost:8000/stores/ST1008/metrics
```

---

## Tests

```bash
cd store-intelligence-system
python -m pytest tests --cov=app       # ~95% coverage, 20 tests
```

Covers: empty store, all-staff, zero-purchase, re-entry dedup, idempotency, partial-success ingest, DB-unavailable → 503.

---

## Stop / Reset

```bash
docker compose down        # stop containers, keep data
docker compose down -v     # stop + wipe postgres volume (clean restart)
```

---

## Companion Docs

- [DESIGN.md](DESIGN.md) — Architecture + AI-Assisted Decisions
- [CHOICES.md](CHOICES.md) — 3 key decisions (model, schema, API)
- [PROJECT_GUIDE.md](PROJECT_GUIDE.md) — Complete walkthrough (file-by-file, API-by-API, full flow)
