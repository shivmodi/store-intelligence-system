// Zone heatmap from /heatmap — score 0-100 (green→red) + avg dwell.
function color(score) {
  if (score <= 0) return '#1f2937'
  if (score < 34) return '#16a34a'
  if (score < 67) return '#eab308'
  return '#ef4444'
}

export default function ZoneHeatmap({ heatmap }) {
  const cells = heatmap?.cells || []
  return (
    <div className="card">
      <h2>
        Zone Heatmap
        {heatmap && !heatmap.data_confidence ? ' · low confidence' : ''}
      </h2>
      <div className="heat-grid">
        {cells.map((c) => (
          <div className="heat-cell" key={c.zone_id}
               style={{ background: color(c.score) }}>
            <div className="name">{c.zone_id.replace('_', ' ')}</div>
            <div className="cnt">{c.visit_frequency}</div>
            <div style={{ fontSize: 11, opacity: 0.85 }}>
              {c.avg_dwell_seconds}s avg · score {c.score}
            </div>
          </div>
        ))}
        {cells.length === 0 && <div className="empty">No zone data yet…</div>}
      </div>
    </div>
  )
}
