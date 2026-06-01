// Top-level live KPIs + per-zone occupancy bars. Driven by WebSocket ticks.
export default function LiveMetrics({ occupancy }) {
  const total = occupancy?.total ?? 0
  const zones = occupancy?.zones ?? {}
  const avgDwell = occupancy?.avg_dwell_seconds ?? 0
  const maxZone = Math.max(1, ...Object.values(zones))
  const activeZones = Object.values(zones).filter((c) => c > 0).length

  return (
    <div className="card">
      <h2>Live Metrics</h2>
      <div className="metric-row">
        <div className="metric">
          <div className="value">{total}</div>
          <div className="label">People in store</div>
        </div>
        <div className="metric">
          <div className="value">{activeZones}</div>
          <div className="label">Active zones</div>
        </div>
        <div className="metric">
          <div className="value">{avgDwell.toFixed(0)}s</div>
          <div className="label">Avg dwell time</div>
        </div>
      </div>

      <div className="zone-list" style={{ marginTop: 16 }}>
        {Object.entries(zones).map(([name, count]) => (
          <div className="zone-item" key={name}>
            <span style={{ textTransform: 'capitalize', width: 90 }}>{name}</span>
            <div style={{ flex: 1, margin: '0 12px' }}>
              <div
                className="zone-bar"
                style={{ width: `${(count / maxZone) * 100}%` }}
              />
            </div>
            <strong>{count}</strong>
          </div>
        ))}
        {Object.keys(zones).length === 0 && (
          <div className="empty">Waiting for occupancy data…</div>
        )}
      </div>
    </div>
  )
}
