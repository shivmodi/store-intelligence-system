"""Structured request logging + a trace_id per request.

Part C requires every request to log: trace_id, store_id, endpoint,
latency_ms, event_count (for ingest), status_code. We emit one JSON line per
request so logs are machine-parseable by any aggregator. The trace_id is also
returned as the `X-Trace-Id` response header so a client/on-call engineer can
correlate a response with its log line.
"""
import json
import logging
import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

logger = logging.getLogger("app.access")

_STORE_RE = re.compile(r"/stores/([^/]+)")


def _store_from_path(path: str) -> str:
    m = _STORE_RE.search(path)
    return m.group(1) if m else "-"


class StructuredLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        trace_id = request.headers.get("X-Trace-Id") or str(uuid.uuid4())
        request.state.trace_id = trace_id
        # event_count is populated by the ingest handler via request.state.
        request.state.event_count = None
        start = time.perf_counter()

        try:
            response = await call_next(request)
            status = response.status_code
        except Exception:
            # Should be rare — exception handlers convert known errors first.
            self._log(trace_id, request, 500, start)
            raise

        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        response.headers["X-Trace-Id"] = trace_id
        self._emit(trace_id, request, status, latency_ms)
        return response

    @staticmethod
    def _emit(trace_id, request, status, latency_ms):
        record = {
            "trace_id": trace_id,
            "store_id": _store_from_path(request.url.path),
            "endpoint": request.url.path,
            "method": request.method,
            "latency_ms": latency_ms,
            "event_count": getattr(request.state, "event_count", None),
            "status_code": status,
        }
        logger.info(json.dumps(record))

    def _log(self, trace_id, request, status, start):
        self._emit(trace_id, request, status,
                   round((time.perf_counter() - start) * 1000, 2))
