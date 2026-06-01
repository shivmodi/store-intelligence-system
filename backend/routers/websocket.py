"""WebSocket stream for the dashboard.

Pushes a live payload (~1 Hz) containing current occupancy, camera status, the
latest annotated frame (base64 JPEG) and any new events since the last tick.
Events are tailed directly from the Redis stream with XREAD so the socket is
fully decoupled from the DB-persistence consumer.
"""
import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

import config
import redis_client

logger = logging.getLogger("backend.ws")
router = APIRouter()


@router.websocket("/ws/stream")
async def stream(ws: WebSocket) -> None:
    await ws.accept()
    logger.info("WebSocket client connected.")
    last_id = "$"  # only events that arrive after connect
    include_frame = ws.query_params.get("frame", "1") != "0"

    try:
        while True:
            client = redis_client.get_client()
            new_events = []
            if client is not None:
                try:
                    # Non-blocking-ish tail of the event stream.
                    resp = await asyncio.to_thread(
                        client.xread, {config.EVENT_STREAM: last_id},
                        count=20, block=900)
                    for _stream, messages in resp or []:
                        for msg_id, fields in messages:
                            last_id = msg_id
                            try:
                                new_events.append(json.loads(fields["data"]))
                            except Exception:
                                pass
                except Exception as exc:
                    logger.debug("WS stream read issue: %s", exc)
                    await asyncio.sleep(1.0)

            occ = redis_client.get_occupancy()
            payload = {
                "type": "tick",
                "occupancy": {
                    "total": occ.get("total", 0),
                    "zones": occ.get("zone_counts", {}),
                    "avg_dwell_seconds": occ.get("avg_dwell_seconds", 0.0),
                },
                "camera_online": redis_client.camera_online(),
                "events": new_events,
            }
            if include_frame:
                payload["frame"] = redis_client.get_latest_frame()

            await ws.send_text(json.dumps(payload))
            # If XREAD blocked, it already paced us; otherwise small sleep.
            if not new_events:
                await asyncio.sleep(0.5)
    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected.")
    except Exception as exc:
        logger.error("WebSocket error: %s", exc)
        try:
            await ws.close()
        except Exception:
            pass
