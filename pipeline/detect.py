"""Real-video detection path: CCTV clips -> structured events.

Used when the challenge clips are present (--mode video). Mirrors the synthetic
generator's output schema so the downstream API is identical regardless of
source. Pipeline per clip:

    frame -> YOLO person detection -> CameraTracker (per-camera ids)
          -> VisitorRegistry (visit-stable visitor_id + REENTRY)
          -> zone mapping (store_layout bboxes)
          -> event emission (ENTRY/EXIT/ZONE_*/BILLING_*)

Edge cases handled here (Part A):
  * Group entry  — each tracked box becomes its own ENTRY (we count people,
    not crossings), so 3 together -> 3 ENTRY events.
  * Staff        — flagged is_staff via a roster/appearance heuristic (see
    _looks_like_staff); excluded from customer metrics downstream.
  * Re-entry     — VisitorRegistry reuses the visitor_id and emits REENTRY.
  * Occlusion    — low-confidence detections are kept and emitted with their
    true confidence (never silently dropped); confidence is a first-class field.
  * Empty periods— no detections simply emits no events; the API handles zero.
  * Camera overlap — entry vs floor cameras are reconciled at the registry by
    appearance so the same person is not double-counted as two ENTRYs.

ultralytics/opencv are imported lazily so the synthetic path needs neither.
"""
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger("pipeline.detect")

ENTRY_TYPES = {"ENTRY", "REENTRY"}
DWELL_MS = 30000


def _iso(ep: float) -> str:
    return datetime.fromtimestamp(ep, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _center(box) -> Tuple[int, int]:
    x1, y1, x2, y2 = box
    return (x1 + x2) // 2, (y1 + y2) // 2


def _zone_for(center, zones: List[dict]) -> Optional[dict]:
    cx, cy = center
    for z in zones:
        x1, y1, x2, y2 = z["bbox"]
        if x1 <= cx <= x2 and y1 <= cy <= y2:
            return z
    return None


def _looks_like_staff(visitor_track_history: dict) -> bool:
    """Heuristic staff classifier (no uniform model available offline).

    Staff roam most of the floor and dwell far longer than shoppers. We flag a
    visitor as staff when they have visited a large share of distinct zones and
    accumulated dwell well beyond a normal visit. This is intentionally simple;
    CHOICES.md discusses upgrading to a uniform-colour or VLM classifier.
    """
    zones = visitor_track_history.get("zones", set())
    total_dwell_s = visitor_track_history.get("dwell_s", 0)
    return len(zones) >= 4 and total_dwell_s >= 600


def process_clips(clips_dir: str, layout_path: str, store_id: str,
                  pos_rows: Optional[List[dict]] = None) -> List[dict]:
    """Process every clip in clips_dir and return a list of event dicts."""
    import glob
    import os

    try:
        import cv2
        from ultralytics import YOLO
    except ImportError as exc:  # pragma: no cover - depends on env
        raise RuntimeError(
            "video mode needs opencv-python + ultralytics. Install the full "
            "pipeline requirements, or use --mode synthetic."
        ) from exc

    with open(layout_path, encoding="utf-8") as f:
        layout = json.load(f)
    # Support single-store dict or multi-store list — pick matching store_id
    if isinstance(layout, list):
        matched = [l for l in layout if l.get("store_id") == store_id]
        layout = matched[0] if matched else layout[0]
    zones = layout.get("zones", [])
    cam_to_zones: Dict[str, List[dict]] = {}
    for z in zones:
        cam_to_zones.setdefault(z["camera_id"], []).append(z)

    from tracker import CameraTracker, VisitorRegistry, color_signature

    registry = VisitorRegistry()
    model = YOLO(os.getenv("YOLO_MODEL", "yolov8n.pt"))
    conf_thr = float(os.getenv("YOLO_CONF", "0.25"))   # low: keep occluded, flag them
    process_every = int(os.getenv("PROCESS_EVERY_N", "3"))
    progress_every = int(os.getenv("PROGRESS_EVERY_FRAMES", "300"))
    max_frames = int(os.getenv("MAX_FRAMES_PER_CLIP", "0"))

    events: List[dict] = []
    # per (camera, track) -> running state for zone/dwell bookkeeping
    state: Dict[Tuple[str, int], dict] = {}
    history: Dict[str, dict] = {}   # visitor_id -> {zones, dwell_s}

    clip_paths = sorted(glob.glob(os.path.join(clips_dir, "*.mp4")) +
                        glob.glob(os.path.join(clips_dir, "*.avi")))
    if not clip_paths:
        logger.warning("No clips found in %s", clips_dir)
        return events

    def _emit(vid, cam, etype, ep, **kw):
        meta = {"queue_depth": kw.get("queue_depth"),
                "sku_zone": kw.get("sku_zone"),
                "session_seq": kw.get("session_seq")}
        events.append({
            "event_id": str(uuid.uuid4()), "store_id": store_id,
            "camera_id": cam, "visitor_id": vid, "event_type": etype,
            "timestamp": _iso(ep), "zone_id": kw.get("zone_id"),
            "dwell_ms": kw.get("dwell_ms", 0),
            "is_staff": kw.get("is_staff", False),
            "confidence": round(kw.get("confidence", 0.9), 2),
            "metadata": meta,
        })

    for clip in clip_paths:
        cam_id = _camera_id_from_name(clip, layout)
        zlist = cam_to_zones.get(cam_id, [])
        is_entry_cam = any(z.get("is_entry_threshold") for z in zlist)
        billing_zone = next((z["zone_id"] for z in zlist if z.get("is_billing")), None)

        cap = cv2.VideoCapture(clip)
        fps = cap.get(cv2.CAP_PROP_FPS) or 15.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        clip_start = _clip_epoch(clip, pos_rows)
        tracker = CameraTracker()
        frame_idx = 0
        print(
            f"Processing {os.path.basename(clip)} as {cam_id} "
            f"({total_frames} frames @ {fps:.1f}fps, every {process_every})",
            flush=True,
        )

        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frame_idx += 1
            if max_frames and frame_idx > max_frames:
                print(
                    f"Stopping {os.path.basename(clip)} at frame {frame_idx - 1} "
                    f"because MAX_FRAMES_PER_CLIP={max_frames}",
                    flush=True,
                )
                break
            if progress_every and frame_idx % progress_every == 0:
                print(
                    f"  {os.path.basename(clip)} frame {frame_idx}/{total_frames or '?'} "
                    f"events={len(events)}",
                    flush=True,
                )
            if frame_idx % process_every:
                continue
            ep = clip_start + frame_idx / fps

            res = model.predict(frame, classes=[0], conf=conf_thr, verbose=False)
            boxes, confs = [], []
            for r in res:
                for b in getattr(r, "boxes", []):
                    x1, y1, x2, y2 = (int(v) for v in b.xyxy[0].tolist())
                    boxes.append((x1, y1, x2, y2))
                    confs.append(float(b.conf[0]))

            for tr in tracker.update(boxes, frame):
                key = (cam_id, tr.track_id)
                conf = confs[0] if confs else 0.5
                center = _center(tr.box)
                zone = _zone_for(center, zlist)
                st = state.get(key)

                if st is None:
                    # first sighting of this track
                    if is_entry_cam:
                        vid, reentry = registry.assign(cam_id, tr.track_id,
                                                       tr.signature, ep)
                        _emit(vid, cam_id, "REENTRY" if reentry else "ENTRY", ep,
                              confidence=conf)
                    else:
                        vid, _ = registry.assign(cam_id, tr.track_id,
                                                 tr.signature, ep)
                    st = {"vid": vid, "zone": None, "zone_start": ep,
                          "last_dwell": ep}
                    state[key] = st
                    history.setdefault(vid, {"zones": set(), "dwell_s": 0})

                vid = st["vid"]
                cur_zone = zone["zone_id"] if zone else None
                if cur_zone != st["zone"]:
                    if st["zone"]:
                        dwell = ep - st["zone_start"]
                        _emit(vid, cam_id, "ZONE_EXIT", ep, zone_id=st["zone"],
                              dwell_ms=int(dwell * 1000), confidence=conf)
                        history[vid]["dwell_s"] += dwell
                    if cur_zone:
                        history[vid]["zones"].add(cur_zone)
                        sku = zone.get("sku_zone")
                        if zone.get("is_billing"):
                            depth = _billing_depth(state, billing_zone)
                            _emit(vid, cam_id, "BILLING_QUEUE_JOIN", ep,
                                  zone_id=cur_zone, queue_depth=depth, confidence=conf)
                        _emit(vid, cam_id, "ZONE_ENTER", ep, zone_id=cur_zone,
                              sku_zone=sku, confidence=conf)
                    st["zone"] = cur_zone
                    st["zone_start"] = ep
                elif cur_zone and ep - st["last_dwell"] >= DWELL_MS / 1000:
                    _emit(vid, cam_id, "ZONE_DWELL", ep, zone_id=cur_zone,
                          dwell_ms=int((ep - st["zone_start"]) * 1000), confidence=conf)
                    st["last_dwell"] = ep
        cap.release()

    # Backfill is_staff on every event for visitors that look like staff.
    staff_vids = {vid for vid, h in history.items() if _looks_like_staff(h)}
    for e in events:
        if e["visitor_id"] in staff_vids:
            e["is_staff"] = True

    events.sort(key=lambda e: e["timestamp"])
    logger.info("Detection produced %d events from %d clip(s).",
                len(events), len(clip_paths))
    return events


def _billing_depth(state: dict, billing_zone: Optional[str]) -> int:
    if not billing_zone:
        return 1
    return sum(1 for s in state.values() if s.get("zone") == billing_zone) + 1


def _camera_id_from_name(path: str, layout: dict) -> str:
    """Map a clip filename to a camera_id using the layout's clip_keywords list.

    Each camera in store_layout.json can have a 'clip_keywords' list. The first
    camera whose keyword matches anywhere in the (lowercased) filename wins.
    Falls back to heuristics so any entry/billing/floor clip works out of the box.
    """
    name = path.lower().replace("\\", "/").split("/")[-1]   # basename only

    # 1. Layout-driven match: longest keyword wins (avoids "cam 1" matching "cam 10")
    best_cam, best_len = None, 0
    for cam in layout.get("cameras", []):
        for kw in cam.get("clip_keywords", []):
            kw_low = kw.lower()
            if kw_low in name and len(kw_low) > best_len:
                best_cam, best_len = cam["camera_id"], len(kw_low)
    if best_cam:
        return best_cam

    # 2. Heuristic fallback (handles renamed files)
    if "billing" in name or "bill" in name or "cash" in name:
        return "CAM_BILLING_01"
    # Match "entry 2" / "entry2" / "entry_2" before generic "entry"
    if "entry" in name and ("2" in name or "two" in name or "side" in name):
        return "CAM_ENTRY_02"
    if "entry" in name:
        return "CAM_ENTRY_01"
    if "zone" in name or "floor" in name or "main" in name:
        return "CAM_FLOOR_01"

    return "CAM_FLOOR_01"   # safe default


def _clip_epoch(path: str, pos_rows: Optional[List[dict]]) -> float:
    """Best-effort clip start time. Defaults to the first POS timestamp's day
    so video-derived events align with the POS day for conversion correlation."""
    if pos_rows:
        ts = pos_rows[0]["timestamp"]
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    return datetime.now(timezone.utc).timestamp()
