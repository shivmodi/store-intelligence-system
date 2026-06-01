// Hourly traffic trends (occupancy + events) from /analytics/trends.
import { useEffect, useState } from 'react'
import {
  Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { getJSON } from '../api'

export default function PeakHoursChart() {
  const [data, setData] = useState([])

  useEffect(() => {
    let alive = true
    const load = () =>
      getJSON('/analytics/trends?hours=24')
        .then((d) => {
          if (!alive) return
          setData(
            (d.points || []).map((p) => ({
              hour: p.bucket.slice(11, 16),
              occupancy: p.total_count,
              events: p.event_count,
            })),
          )
        })
        .catch(() => {})
    load()
    const id = setInterval(load, 15000)
    return () => {
      alive = false
      clearInterval(id)
    }
  }, [])

  return (
    <div className="card">
      <h2>Traffic Trends (24h)</h2>
      {data.length === 0 ? (
        <div className="empty">
          Collecting data… snapshots are written every minute.
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={240}>
          <AreaChart data={data}>
            <defs>
              <linearGradient id="occ" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.7} />
                <stop offset="95%" stopColor="#3b82f6" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#2d3a4d" />
            <XAxis dataKey="hour" stroke="#8b98a9" fontSize={11} />
            <YAxis stroke="#8b98a9" fontSize={11} />
            <Tooltip
              contentStyle={{ background: '#1a2230', border: '1px solid #2d3a4d' }}
            />
            <Area
              type="monotone"
              dataKey="occupancy"
              stroke="#3b82f6"
              fill="url(#occ)"
            />
          </AreaChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
