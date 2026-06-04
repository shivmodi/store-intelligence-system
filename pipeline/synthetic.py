"""Synthetic event generator (simulated real-time detection output).

When real CCTV clips are available the YOLO+tracker path in detect.py produces
the same event schema. When they are not (the common case for a reviewer), this
generator produces a realistic day of behavioural events for store ST1008 that:

  * is aligned to the REAL POS transactions (data/pos_transactions.csv) — each
    transaction gets a visitor who was in the billing zone ~2 min earlier, so
    the conversion-rate correlation in the API is genuine and non-trivial;
  * includes non-converting browsers so conversion rate is realistic (< 100%);
  * exercises every required edge case so the pipeline is provably handling
    them: group entry (3 ENTRY in one second), staff movement (is_staff=true,
    excluded from metrics), re-entry (EXIT then REENTRY, same visitor_id),
    partial occlusion (low confidence, NOT dropped), billing-queue buildup
    (queue_depth on JOIN) and abandonment.

Output events conform exactly to the challenge schema, so they can be written
to sample_events.jsonl and/or POSTed to /events/ingest.
"""
import json
import random
import uuid
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

ENTRY_CAM = "CAM_ENTRY_01"
FLOOR_CAM = "CAM_FLOOR_01"
BILLING_CAM = "CAM_BILLING_01"

BROWSE_ZONES = ["FOH", "MAKEUP_UNIT", "BACK_WALL", "BOTTOM_SHELF"]
BILLING_ZONE = "CASH_COUNTER"


def _vid() -> str:
    return "VIS_" + uuid.uuid4().hex[:8]


def _iso(ep: float) -> str:
    return datetime.fromtimestamp(ep, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class _Emitter:
    """Builds schema-correct events and keeps per-visitor session_seq."""

    def __init__(self, store_id: str):
        self.store_id = store_id
        self.events: List[dict] = []
        self._seq: Dict[str, int] = {}

    def emit(self, visitor_id, camera_id, event_type, ep, *, zone_id=None,
             dwell_ms=0, is_staff=False, confidence=0.92, queue_depth=None,
             sku_zone=None) -> None:
        self._seq[visitor_id] = self._seq.get(visitor_id, 0) + 1
        self.events.append({
            "event_id": str(uuid.uuid4()),
            "store_id": self.store_id,
            "camera_id": camera_id,
            "visitor_id": visitor_id,
            "event_type": event_type,
            "timestamp": _iso(ep),
            "zone_id": zone_id,
            "dwell_ms": dwell_ms,
            "is_staff": is_staff,
            "confidence": round(confidence, 2),
            "metadata": {
                "queue_depth": queue_depth,
                "sku_zone": sku_zone,
                "session_seq": self._seq[visitor_id],
            },
        })


def _browse(em: _Emitter, vid: str, start_ep: float, zones: List[str],
            is_staff: bool = False, occluded: bool = False) -> float:
    """Walk a visitor through some zones, emitting ENTER/DWELL/EXIT."""
    ep = start_ep
    for z in zones:
        conf = random.uniform(0.30, 0.45) if occluded else random.uniform(0.80, 0.97)
        em.emit(vid, FLOOR_CAM, "ZONE_ENTER", ep, zone_id=z,
                is_staff=is_staff, confidence=conf, sku_zone=_sku_for(z))
        dwell_s = random.randint(20, 90)
        # ZONE_DWELL every 30s of continued dwell.
        t = 30
        while t <= dwell_s:
            em.emit(vid, FLOOR_CAM, "ZONE_DWELL", ep + t, zone_id=z,
                    dwell_ms=t * 1000, is_staff=is_staff,
                    confidence=conf, sku_zone=_sku_for(z))
            t += 30
        ep += dwell_s
        em.emit(vid, FLOOR_CAM, "ZONE_EXIT", ep, zone_id=z, dwell_ms=dwell_s * 1000,
                is_staff=is_staff, confidence=conf, sku_zone=_sku_for(z))
        ep += random.randint(3, 12)
    return ep


def _sku_for(zone: str) -> Optional[str]:
    return {"MAKEUP_UNIT": "makeup", "BACK_WALL": "skin",
            "BOTTOM_SHELF": "hair"}.get(zone)


def generate(store_id: str, pos_rows: List[dict],
             extra_browsers: int = 18, n_staff: int = 3,
             seed: int = 42) -> List[dict]:
    random.seed(seed)
    em = _Emitter(store_id)

    # --- staff: roam all zones repeatedly, flagged is_staff (excluded later) ---
    if pos_rows:
        day0 = _epoch(pos_rows[0]["timestamp"])
    else:
        day0 = datetime.now(timezone.utc).timestamp() - 6 * 3600
    for _ in range(n_staff):
        sid = _vid()
        ep = day0 + random.randint(0, 600)
        em.emit(sid, ENTRY_CAM, "ENTRY", ep, confidence=0.95, is_staff=True)
        for _ in range(random.randint(3, 5)):
            ep = _browse(em, sid, ep + 30, random.sample(BROWSE_ZONES, 3),
                         is_staff=True)

    # --- converting visitors: one per POS transaction, billing presence ~2 min
    #     before the transaction so the API's POS correlation marks them. ---
    queue_depth = 0
    for i, txn in enumerate(pos_rows):
        txn_ep = _epoch(txn["timestamp"])
        vid = _vid()
        enter_ep = txn_ep - random.randint(360, 600)   # entered 6-10 min before
        em.emit(vid, ENTRY_CAM, "ENTRY", enter_ep, confidence=0.93)
        after = _browse(em, vid, enter_ep + 10,
                        random.sample(BROWSE_ZONES, random.randint(1, 3)))
        # join billing queue ~2-4 min before the transaction
        join_ep = txn_ep - random.randint(120, 240)
        queue_depth = max(1, (queue_depth + random.randint(-1, 2)))
        # periodically simulate a queue buildup spike
        if i % 7 == 6:
            queue_depth += random.randint(4, 6)
        em.emit(vid, BILLING_CAM, "BILLING_QUEUE_JOIN", join_ep,
                zone_id=BILLING_ZONE, confidence=0.9, queue_depth=queue_depth)
        em.emit(vid, BILLING_CAM, "ZONE_ENTER", join_ep, zone_id=BILLING_ZONE,
                confidence=0.9)
        # exits the store shortly after paying
        em.emit(vid, ENTRY_CAM, "EXIT", txn_ep + random.randint(30, 120),
                confidence=0.9)
        queue_depth = max(0, queue_depth - 1)

    # --- non-converting browsers: enter, browse, leave without buying ---
    for _ in range(extra_browsers):
        vid = _vid()
        ep = day0 + random.uniform(0, (pos_rows and (_epoch(pos_rows[-1]["timestamp"]) - day0)) or 36000)
        occluded = random.random() < 0.25
        em.emit(vid, ENTRY_CAM, "ENTRY", ep, confidence=0.9)
        end = _browse(em, vid, ep + 10, random.sample(BROWSE_ZONES,
                      random.randint(1, 3)), occluded=occluded)
        # a few abandon the billing queue
        if random.random() < 0.3:
            em.emit(vid, BILLING_CAM, "BILLING_QUEUE_JOIN", end,
                    zone_id=BILLING_ZONE, confidence=0.85, queue_depth=queue_depth + 1)
            em.emit(vid, BILLING_CAM, "BILLING_QUEUE_ABANDON", end + 90,
                    zone_id=BILLING_ZONE, confidence=0.85)
        em.emit(vid, ENTRY_CAM, "EXIT", end + random.randint(20, 90), confidence=0.9)

    # --- group entry: 3 people through the door within the same second ---
    grp_ep = day0 + 1500
    for _ in range(3):
        gid = _vid()
        em.emit(gid, ENTRY_CAM, "ENTRY", grp_ep, confidence=0.88)
        _browse(em, gid, grp_ep + 15, random.sample(BROWSE_ZONES, 2))

    # --- re-entry: same visitor exits and returns (REENTRY, not new ENTRY) ---
    rid = _vid()
    re_ep = day0 + 2000
    em.emit(rid, ENTRY_CAM, "ENTRY", re_ep, confidence=0.92)
    _browse(em, rid, re_ep + 10, ["FOH"])
    em.emit(rid, ENTRY_CAM, "EXIT", re_ep + 200, confidence=0.9)
    em.emit(rid, ENTRY_CAM, "REENTRY", re_ep + 600, confidence=0.9)
    _browse(em, rid, re_ep + 620, ["MAKEUP_UNIT", "BACK_WALL"])

    em.events.sort(key=lambda e: e["timestamp"])
    return em.events


def _epoch(iso: str) -> float:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
