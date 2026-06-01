import { useWebSocket } from './hooks/useWebSocket'
import LiveMetrics from './components/LiveMetrics'
import VideoFeed from './components/VideoFeed'
import AlertPanel from './components/AlertPanel'
import ZoneHeatmap from './components/ZoneHeatmap'
import PeakHoursChart from './components/PeakHoursChart'
import EventLog from './components/EventLog'

export default function App() {
  const { connected, tick, liveEvents } = useWebSocket()
  const occupancy = tick?.occupancy ?? { total: 0, zones: {}, avg_dwell_seconds: 0 }
  const cameraOnline = tick?.camera_online ?? false

  return (
    <div className="app">
      <div className="header">
        <h1>🛒 Store Intelligence System</h1>
        <span className="status-pill">
          <span className={`dot ${connected ? 'online' : 'offline'}`} />
          {connected ? 'Connected' : 'Reconnecting…'}
        </span>
      </div>

      <div className="grid">
        <VideoFeed frame={tick?.frame} cameraOnline={cameraOnline} />
        <LiveMetrics occupancy={occupancy} />
      </div>

      <div className="grid-3">
        <ZoneHeatmap zones={occupancy.zones} />
        <AlertPanel liveEvents={liveEvents} />
        <EventLog liveEvents={liveEvents} />
      </div>

      <div style={{ marginTop: 16 }}>
        <PeakHoursChart />
      </div>
    </div>
  )
}
