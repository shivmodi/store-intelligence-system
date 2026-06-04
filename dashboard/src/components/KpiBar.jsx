// Headline KPIs from /metrics — conversion rate is the North Star.
export default function KpiBar({ metrics }) {
  const m = metrics || {}
  const conv = ((m.conversion_rate ?? 0) * 100).toFixed(1)
  const aband = ((m.abandonment_rate ?? 0) * 100).toFixed(1)
  return (
    <div className="card">
      <h2>Live Metrics · {m.store_id || '—'}</h2>
      <div className="metric-row">
        <div className="metric">
          <div className="value">{m.unique_visitors ?? 0}</div>
          <div className="label">Unique visitors</div>
        </div>
        <div className="metric">
          <div className="value" style={{ color: 'var(--green)' }}>{conv}%</div>
          <div className="label">Conversion rate</div>
        </div>
        <div className="metric">
          <div className="value">{m.converted_visitors ?? 0}</div>
          <div className="label">Converted</div>
        </div>
        <div className="metric">
          <div className="value">{m.current_queue_depth ?? 0}</div>
          <div className="label">Queue depth</div>
        </div>
        <div className="metric">
          <div className="value">{aband}%</div>
          <div className="label">Abandonment</div>
        </div>
        <div className="metric">
          <div className="value">{m.total_transactions ?? 0}</div>
          <div className="label">POS txns</div>
        </div>
      </div>
    </div>
  )
}
