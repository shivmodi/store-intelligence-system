// Active anomalies from /anomalies, colour-coded by severity.
const SEV = { CRITICAL: 'HIGH', WARN: 'MEDIUM', INFO: 'INFO' }

export default function AnomalyPanel({ anomalies }) {
  const list = anomalies?.anomalies || []
  return (
    <div className="card">
      <h2>Anomalies ({list.length})</h2>
      <div className="alerts">
        {list.length === 0 && <div className="empty">No active anomalies 🎉</div>}
        {list.map((a, i) => (
          <div className={`alert ${SEV[a.severity] || 'INFO'}`} key={i}>
            <div className="type">
              {a.type} · {a.severity}{a.zone_id ? ` · ${a.zone_id}` : ''}
            </div>
            <div>{a.description}</div>
            <div style={{ color: 'var(--muted)', fontSize: 12, marginTop: 4 }}>
              ▸ {a.suggested_action}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
