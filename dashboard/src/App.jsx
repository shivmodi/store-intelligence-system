import { useEffect, useState } from 'react'
import { DEFAULT_STORE_ID, STORE_IDS, usePoll } from './api'
import KpiBar from './components/KpiBar'
import FunnelChart from './components/FunnelChart'
import ZoneHeatmap from './components/ZoneHeatmap'
import AnomalyPanel from './components/AnomalyPanel'
import DwellChart from './components/DwellChart'

export default function App() {
  const initialStore = new URLSearchParams(window.location.search).get('store')
    || window.localStorage.getItem('storeId')
    || DEFAULT_STORE_ID
  const [storeId, setStoreId] = useState(initialStore)

  useEffect(() => {
    window.localStorage.setItem('storeId', storeId)
    const url = new URL(window.location.href)
    url.searchParams.set('store', storeId)
    window.history.replaceState({}, '', url)
  }, [storeId])

  // Poll the Intelligence API: this proves the pipeline -> API -> dashboard loop is live.
  const { data: metrics, connected } = usePoll(`/stores/${storeId}/metrics`, 3000)
  const { data: funnel } = usePoll(`/stores/${storeId}/funnel`, 5000)
  const { data: heatmap } = usePoll(`/stores/${storeId}/heatmap`, 5000)
  const { data: anomalies } = usePoll(`/stores/${storeId}/anomalies`, 5000)

  return (
    <div className="app">
      <div className="header">
        <div>
          <h1>Store Intelligence - {storeId}</h1>
          <div className="store-control">
            <label htmlFor="store-select">Store</label>
            <select
              id="store-select"
              value={storeId}
              onChange={(event) => setStoreId(event.target.value)}
            >
              {STORE_IDS.includes(storeId) ? null : <option value={storeId}>{storeId}</option>}
              {STORE_IDS.map((id) => <option key={id} value={id}>{id}</option>)}
            </select>
          </div>
        </div>
        <span className="status-pill">
          <span className={`dot ${connected ? 'online' : 'offline'}`} />
          {connected ? 'Live' : 'Reconnecting...'}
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
