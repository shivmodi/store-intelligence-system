# DESIGN.md — Store Intelligence System

A plain-language tour of how raw CCTV becomes a live conversion-rate API, why
the pieces fit the way they do, and where AI shaped the design.

---

## 1. The problem, in one line

Offline stores are a data blind spot. We turn camera footage into the same
funnel analytics an e-commerce site has — ending at one **North Star: offline
store conversion rate** = converted unique visitors ÷ unique visitors.

## 2. The pipeline at a glance

```
 CCTV clips ──▶ Detection Pipeline ──▶ events ──▶ POST /events/ingest ──▶ Postgres
 (or synthetic)  detect·track·zones                      │                   │
                 visitor_id·is_staff                      │   live GROUP BY   ▼
                                                          └────────▶ Intelligence API
   POS (pos_transactions.csv) ───────────────────────────────────────▶  /metrics /funnel
                                                                          /heatmap /anomalies
                                                                          /health
                                                                              │
                                                                              ▼
                                                                        Live Dashboard
```

Two inputs (camera-derived events + POS transactions), one store of truth
(events table), every metric computed live. The detection layer and the API are
decoupled by an HTTP ingest seam, so either can change independently.

## 3. Components

### Detection pipeline (`pipeline/`)
Turns frames into the canonical event schema. Two interchangeable sources emit
**identical** events:
- **`detect.py` (real video):** YOLOv8 person detection → `CameraTracker`
  (per-camera IoU tracking) → `VisitorRegistry` (appearance Re-ID that assigns a
  visit-stable `visitor_id` and detects re-entry) → zone mapping from
  `store_layout.json` → event emission.
- **`synthetic.py` (default):** generates a realistic, **POS-aligned** day of
  events when no clips are present — so the whole system is demonstrable with
  zero footage and the conversion correlation is genuine, not faked.

Every edge case from the brief is handled explicitly: group entry (per-person
ENTRY), staff (optional roster + behavioural flag, excluded downstream), re-entry
(REENTRY reuses the id), partial occlusion (low confidence kept and flagged),
empty periods (no events; API tolerates zero), camera overlap (reconciled at the
registry by appearance).

### Intelligence API (`app/`)
FastAPI. `ingestion.py` validates/dedupes/persists; the analytics modules
(`metrics`, `funnel`, `heatmap`, `anomalies`, `health`) compute live from the
events table. `sessions.py` is the shared heart: it reconstructs per-`visitor_id`
sessions and correlates billing presence with POS transactions to decide
conversion. Cross-cutting concerns — structured per-request logging with a
`trace_id`, and DB-error → 503 — live in `logging_mw.py` and the exception
handlers in `main.py`.

### Storage
One `events` table, `event_id` as PK (idempotency for free). SQLite locally and
in tests (zero infra); Postgres in Docker (and the basis for the graceful-503
story). Selected purely by `DATABASE_URL`.

### Reference data (`data/`)
Staff data is optional: when the POS export contains salesperson fields,
`scripts/prepare_pos.py` writes `staff_roster.json`; otherwise video mode uses
behavioural staff heuristics and the API still excludes any event with
`is_staff=true`.
`store_layout.json` (zones, cameras, open hours, optional staff metadata) and
`pos_transactions.csv` (derived from the store's **real** POS export via
`scripts/prepare_pos.py`, IST→UTC). These ground the system in real data so
outputs vary with input.

## 4. How a metric is computed (conversion rate)

1. Pull all events for the store in the window (anchored to the latest event).
2. Group into sessions by `visitor_id`; drop `is_staff`.
3. A session is **converted** if the visitor was in the billing zone within
   `POS_CORRELATION_MINUTES` (5) before a POS transaction; each transaction
   converts at most one visitor, so conversions never exceed transactions.
4. `conversion_rate = converted ÷ unique_visitors` (0.0 when no visitors — never
   null, never a divide-by-zero).

The funnel reuses the same sessions (Entry → Zone Visit → Billing Queue →
Purchase), so a re-entering customer is one visitor at every stage.

## 5. Production posture (Part C)

- **One command:** `docker compose up --build` brings up Postgres, the API, the
  pipeline (which ingests a day of events) and the dashboard.
- **Observability:** one structured JSON log line per request — `trace_id`,
  `store_id`, `endpoint`, `latency_ms`, `event_count`, `status_code` — and an
  accurate `/health` with per-store `STALE_FEED`.
- **Idempotency:** re-POSTing a batch is safe (PK collision → counted, not
  duplicated); a test asserts it.
- **Graceful degradation:** a DB error becomes HTTP 503 with a structured body
  and a `trace_id`, never a raw stack trace; a test forces this path.
- **Tests:** pytest suite at ~95% statement coverage covering empty store,
  all-staff, zero-purchase, re-entry dedup, partial-success ingest and the 503.

## 6. Scaling notes (what breaks at 40 live stores)

Live `GROUP BY` per request is fine for one store/day but is the first thing to
strain under 40 stores streaming concurrently. The fix path, in order: add a
`(store_id, ts_epoch)` composite index (present); cache `/metrics` per store for
a few seconds; precompute rolling session aggregates on ingest; and only then
introduce a broker (Kafka, partitioned by `store_id`) in front of ingest. The
HTTP ingest seam means none of these touch the detection pipeline.

---

## 7. AI-Assisted Decisions

Three places an LLM materially shaped the design — and how I responded.

**(a) Re-ID approach — I overrode the AI.** The model recommended OSNet/torchreid
embeddings for `visitor_id`. I rejected it: the dependency/weight cost wasn't
justified by a rubric that explicitly de-prioritises accuracy, and it would make
the *failure mode* harder to articulate. I shipped a transparent colour-histogram
+ exit-time-gallery Re-ID instead, and documented exactly when it fails. (See
CHOICES.md Decision 1.)

**(b) Idempotency mechanism — I agreed, then simplified.** The AI flagged that
"idempotent ingest" usually needs a dedup/seen-keys table. I agreed with the
requirement but simplified the implementation by making the client-generated
`event_id` the primary key, so duplicates collide naturally. The AI's framing
("you must handle replays") was right; its suggested mechanism was heavier than
needed.

**(c) "Real-time" window semantics — AI surfaced the bug.** My first cut anchored
the analytics window to wall-clock `now`, and when I described that the demo data
is historical (10 April) the LLM pointed out the default 24h window would return
an empty "today." That prompted the latest-event anchoring in `sessions.py`,
while keeping `/health` on the wall clock for true liveness. The AI caught a real
correctness gap; the resolution (and the deliberate split between the two clocks)
was my call.

I also used AI to draft the first pass of the pytest cases (the `# PROMPT:` /
`# CHANGES MADE:` blocks at the top of each test file record the prompt and what
I changed), and critiqued/extended those drafts to cover the edge cases the
rubric names rather than just the happy path.
