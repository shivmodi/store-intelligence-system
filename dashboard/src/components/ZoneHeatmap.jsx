// Color-coded zone occupancy grid. Green = quiet, red = crowded.
function colorFor(count, peak) {
  const ratio = peak > 0 ? count / peak : 0
  if (count === 0) return '#1f2937'
  if (ratio < 0.34) return '#16a34a'
  if (ratio < 0.67) return '#eab308'
  return '#ef4444'
}

export default function ZoneHeatmap({ zones }) {
  const entries = Object.entries(zones || {})
  const peak = Math.max(1, ...entries.map(([, c]) => c))

  return (
    <div className="card">
      <h2>Zone Heatmap</h2>
      <div className="heat-grid">
        {entries.map(([name, count]) => (
          <div
            className="heat-cell"
            key={name}
            style={{ background: colorFor(count, peak) }}
          >
            <div className="name">{name}</div>
            <div className="cnt">{count}</div>
          </div>
        ))}
        {entries.length === 0 && <div className="empty">No zone data yet…</div>}
      </div>
    </div>
  )
}
