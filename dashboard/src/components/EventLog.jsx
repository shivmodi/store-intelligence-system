// Raw live event ticker — shows the event-driven pipeline in action.
export default function EventLog({ liveEvents }) {
  return (
    <div className="card">
      <h2>Live Event Stream</h2>
      <div className="alerts">
        {(!liveEvents || liveEvents.length === 0) && (
          <div className="empty">Listening for events…</div>
        )}
        {(liveEvents || []).map((e, i) => (
          <div className={`alert ${e.severity || 'INFO'}`} key={e.event_id || i}>
            <span className="type">{e.event_type}</span>
            {e.zone ? ` · ${e.zone}` : ''} · count {e.count}
            <div className="time">
              {e.timestamp ? new Date(e.timestamp).toLocaleTimeString() : ''}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
