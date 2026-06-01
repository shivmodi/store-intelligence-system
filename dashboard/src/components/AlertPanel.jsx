// Active alerts pulled from the backend + live alert-class events from the
// WebSocket, merged and de-duplicated by id.
import { useEffect, useState } from 'react'
import { getJSON } from '../api'

const ALERT_TYPES = new Set([
  'ZONE_OVERLOAD', 'PERSON_LOITERING', 'DEAD_ZONE',
  'ANOMALY_CROWD_SPIKE', 'CAMERA_DISCONNECT',
])

function severityClass(sev) {
  if (sev === 'HIGH') return 'HIGH'
  if (sev === 'MEDIUM') return 'MEDIUM'
  return 'INFO'
}

export default function AlertPanel({ liveEvents }) {
  const [serverAlerts, setServerAlerts] = useState([])

  useEffect(() => {
    let alive = true
    const load = () =>
      getJSON('/alerts?active_only=true&limit=30')
        .then((d) => alive && setServerAlerts(d))
        .catch(() => {})
    load()
    const id = setInterval(load, 5000)
    return () => {
      alive = false
      clearInterval(id)
    }
  }, [])

  const liveAlerts = (liveEvents || [])
    .filter((e) => ALERT_TYPES.has(e.event_type))
    .map((e) => ({
      id: e.event_id,
      alert_type: e.event_type,
      zone: e.zone,
      severity: e.severity,
      description: `${e.event_type} ${e.zone ? `in ${e.zone}` : ''} (count ${e.count})`,
      created_at: e.timestamp,
    }))

  const merged = [...liveAlerts, ...serverAlerts]
  const seen = new Set()
  const alerts = merged.filter((a) => {
    if (seen.has(a.id)) return false
    seen.add(a.id)
    return true
  })

  return (
    <div className="card">
      <h2>Active Alerts ({alerts.length})</h2>
      <div className="alerts">
        {alerts.length === 0 && <div className="empty">No active alerts 🎉</div>}
        {alerts.map((a) => (
          <div className={`alert ${severityClass(a.severity)}`} key={a.id}>
            <div className="type">{a.alert_type}</div>
            <div>{a.description}</div>
            <div className="time">
              {a.created_at ? new Date(a.created_at).toLocaleTimeString() : ''}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
