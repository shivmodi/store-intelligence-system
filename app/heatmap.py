"""Zone heatmap — the /heatmap endpoint.

Per zone: visit frequency + avg dwell, plus a 0-100 score (normalised on a
blend of frequency and dwell) ready for grid rendering. data_confidence is
False when there are fewer than HEATMAP_MIN_SESSIONS sessions in the window —
small samples make the heatmap noisy and the flag tells the UI to caveat it.
"""
from typing import Dict, Optional

from sqlalchemy.orm import Session

import config
import store_data
from models import HeatmapCell, HeatmapResponse
from sessions import build_window


def compute_heatmap(db: Session, store_id: str,
                    window_hours: Optional[int] = None) -> HeatmapResponse:
    win = build_window(db, store_id, window_hours)
    customers = win.customer_sessions

    freq: Dict[str, int] = {}
    dwell_total: Dict[str, float] = {}
    for s in customers:
        for zone in s.zones_visited:
            freq[zone] = freq.get(zone, 0) + 1
        for zone, ms in s.dwell_by_zone.items():
            dwell_total[zone] = dwell_total.get(zone, 0.0) + ms

    # Ensure all known store zones appear (even with zero traffic).
    layout = store_data.get_layout(store_id)
    if layout:
        for z in layout.zones:
            freq.setdefault(z, 0)

    max_freq = max(freq.values()) if freq else 0
    max_dwell = max(dwell_total.values()) if dwell_total else 0.0

    cells = []
    for zone in sorted(freq):
        f = freq[zone]
        d = dwell_total.get(zone, 0.0)
        visits = f if f else max(1, int(round(d / config.DWELL_EVENT_MS))) if d else 0
        avg_dwell = round((d / visits) / 1000, 2) if visits else 0.0
        # Score: blend normalised frequency and normalised dwell.
        nf = (f / max_freq) if max_freq else 0.0
        nd = (d / max_dwell) if max_dwell else 0.0
        score = round((0.6 * nf + 0.4 * nd) * 100, 1)
        cells.append(HeatmapCell(zone_id=zone, visit_frequency=f,
                                 avg_dwell_seconds=avg_dwell, score=score))

    n_sessions = len(customers)
    return HeatmapResponse(
        store_id=store_id, window_hours=win.window_hours, cells=cells,
        sessions_in_window=n_sessions,
        data_confidence=n_sessions >= config.HEATMAP_MIN_SESSIONS,
    )
