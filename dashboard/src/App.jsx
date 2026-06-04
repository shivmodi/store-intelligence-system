import { STORE_ID, usePoll } from './api'
import KpiBar from './components/KpiBar'
import FunnelChart from './components/FunnelChart'
import ZoneHeatmap from './components/ZoneHeatmap'
import AnomalyPanel from './components/AnomalyPanel'
import DwellChart from './components/DwellChart'

export default function App() {
  // Poll the Intelligence API — proves the pipeline→API→dashboard loop is live.
  const { data: metrics, connected } = usePoll(`/stores/${STORE_ID}/metrics`, 3000)
  const { data: funnel } = usePoll(`/stores/${STORE_ID}/funnel`, 5000)
  const { data: heatmap } = usePoll(`/stores/${STORE_ID}/heatmap`, 5000)
  const { data: anomalies } = usePoll(`/stores/${STORE_ID}/anomalies`, 5000)

  return (
    <div className="app">
      <div className="header">
        <h1>🛒 Store Intelligence — {STORE_ID}</h1>
        <span className="status-pill">
          <span className={`dot ${connected ? 'online' : 'offline'}`} />
          {connected ? 'Live' : 'Reconnecting…'}
        </span>
      </div>

      <KpiBar metrics={metrics} />

      <div className="grid" style={{ marginTop: 16 }}>
        <FunnelChart funnel={funnel} />
        <AnomalyPanel anomalies={anomalies} />
      </div>

      <div className="grid" style={{ marginTop: 16 }}>
        <ZoneHeatmap heatmap={heatmap} />
        <DwellChart metrics={metrics} />
      </div>
    </div>
  )
}
