# CHOICES.md — Decisions, Trade-offs and Reasoning

Three decisions that shaped this system, each with the options I weighed, what
an LLM suggested, what I actually chose, and why. Where I overrode the AI I say
so and explain the call.

---

## Decision 1 — Detection model (and the staff/Re-ID strategy around it)

**Context.** The detection layer feeds everything; its output quality caps the
score of every downstream metric. The hard parts aren't "detect a person" —
YOLO does that out of the box — they're *direction* (entry vs exit), *identity*
(visitor_id stable across a visit, re-entry), and *staff exclusion*.

**Options considered.**
- **YOLOv8n + IoU/ByteTrack-style tracking + appearance Re-ID** — fast on CPU,
  pre-trained on COCO `person`, no training needed.
- **YOLOv8x / RT-DETR** — higher accuracy, but heavy; on CPU at 15fps over 5
  stores × 3 cameras × 20 min it's impractical for a take-home, and the brief
  explicitly says accuracy is *not* the point.
- **MediaPipe** — great for pose/face but weaker as a general multi-person
  detector across a wide retail floor.
- **OSNet/torchreid for Re-ID** — the "proper" appearance-embedding answer.

**What the AI suggested.** When I described the problem, the LLM pushed
YOLOv8 + DeepSORT and OSNet Re-ID as the "standard stack."

**What I chose, and where I overrode it.** I chose **YOLOv8n** for detection
and a **dependency-light appearance Re-ID** (coarse RGB colour-histogram
signature + an exit-time gallery) instead of OSNet. I overrode the OSNet
suggestion deliberately: pulling in torchreid/OSNet weights triples the image
size and setup friction for a marginal accuracy gain that the rubric does not
reward, and it makes the failure mode *harder* to explain. My histogram Re-ID is
honestly weak — two shoppers in similar clothing exiting and re-entering within
the 10-minute window can be confused — but it is transparent, runs anywhere, and
I can reason about exactly when it breaks (which the follow-up questions probe).
For **staff exclusion** I avoided a uniform classifier I couldn't validate
offline. When the POS export contains salesperson fields, the prep script writes
those identities to `staff_roster.json`; when the resource format does not
include salesperson names, the real-video path falls back to a behavioural
heuristic (a person who visits many zones and dwells unusually long looks like
staff, not a shopper). This is a pragmatic, data-grounded call that a
uniform-colour or VLM classifier would later improve.

**Why it serves the North Star.** Conversion rate is only meaningful if staff
and re-entries don't inflate the denominator. So the model choice optimises for
*clean identity and exclusion*, not raw mAP.

---

## Decision 2 — Event schema design

**Context.** The event is the contract between the pipeline and the API; the
schema has to support every Stage-3 query (metrics, funnel, heatmap, anomalies)
without a redesign.

**Options considered.**
- **Flat, fixed columns only** — simplest, but new event types (e.g. a future
  `FITTING_ROOM_ENTER`) force a migration.
- **Fully document/JSON blob** — flexible but unqueryable and unvalidated.
- **Hybrid: typed top-level fields + an open `metadata` object** — the chosen
  middle path.

**What the AI suggested.** The LLM suggested integer auto-increment IDs for
events/visitors and storing everything relationally.

**What I chose, and where I overrode it.** I kept the **exact challenge schema**
(`event_id`, `store_id`, `camera_id`, `visitor_id`, `event_type`, `timestamp`,
`zone_id`, `dwell_ms`, `is_staff`, `confidence`, `metadata`) and overrode the
integer-ID suggestion in two places:
1. **`event_id` is a client-generated UUID, used as the primary key.** This is
   what makes ingest idempotent *for free* — a re-POST collides on the PK and is
   counted as a duplicate, no extra dedup table. Integer auto-IDs would have
   forced a separate idempotency key anyway.
2. **`visitor_id` is a visit-stable token, not a person ID.** A new visit gets a
   fresh id; `REENTRY` re-uses the original. This makes "dedupe by visitor_id"
   exactly equal to "one session per visit," which is what the funnel needs.
3. **`metadata` is JSON (JSONB on Postgres)** so new event types add fields with
   no migration, while `queue_depth`/`sku_zone`/`session_seq` are promoted to
   real columns because they're queried hot.
I also kept **`confidence` as a first-class field and never drop low-confidence
detections** — the rubric specifically rewards flagging uncertainty over
silently discarding it.

---

## Decision 3 — API architecture: ingest + storage + "now"

**Context.** The API must ingest batches, compute *real-time* metrics, degrade
gracefully, and be operable by someone who didn't write it.

**Options considered.**
- **Pipeline writes straight to the DB** — fewer moving parts, but couples the
  detector to the storage schema and gives no validation/idempotency boundary.
- **Pipeline → `POST /events/ingest` → DB** — a clean ingestion seam where
  validation, dedup and partial-success live. Chosen.
- **Kafka/Redis Streams between them** — overkill for a take-home and adds infra
  the reviewer must stand up.
- **Storage: SQLite vs Postgres.**

**What the AI suggested.** The LLM leaned toward a streaming broker (Kafka) and
pre-aggregating metrics into rollup tables for speed.

**What I chose, and where I overrode it.** I chose a **synchronous
`POST /events/ingest` seam** and **compute every metric live from the raw events
table** — I overrode both the broker and the pre-aggregation suggestions. No
broker, because the ingest endpoint already gives durability + idempotency +
back-pressure at this scale, and a reviewer must not have to run Kafka. No
rollups, because pre-aggregation is precisely what trips the integrity check
("outputs don't vary with input") and hides bugs; at this data volume a live
`GROUP BY` is milliseconds. For **storage I default to SQLite** (zero-infra
local + test runs) and **use Postgres in Docker** — the same SQLAlchemy code,
selected by `DATABASE_URL`. Postgres also makes the **"database unavailable →
HTTP 503"** degradation story real and testable. The one genuinely subtle call:
the analytics window anchors to the **store's latest event timestamp**, not the
wall clock, so a replayed historical day (our real POS is from 10 April) is
fully covered by the default 24h window — while `/health`'s `STALE_FEED` check
deliberately uses the real wall clock, because liveness *is* a wall-clock
concept. That split is the kind of decision I'd defend in review.
