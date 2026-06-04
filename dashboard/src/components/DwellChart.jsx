// Avg dwell per zone from /metrics — where shoppers spend their time.
import {
  Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'

export default function DwellChart({ metrics }) {
  const data = (metrics?.avg_dwell_per_zone || []).map((z) => ({
    zone: z.zone_id.replace('_', ' '),
    dwell: z.avg_dwell_seconds,
    visits: z.visits,
  }))
  return (
    <div className="card">
      <h2>Avg Dwell per Zone (s)</h2>
      {data.length === 0 ? (
        <div className="empty">No dwell data yet…</div>
      ) : (
        <ResponsiveContainer width="100%" height={220}>
          <BarChart data={data}>
            <CartesianGrid strokeDasharray="3 3" stroke="#2d3a4d" />
            <XAxis dataKey="zone" stroke="#8b98a9" fontSize={11} />
            <YAxis stroke="#8b98a9" fontSize={11} />
            <Tooltip contentStyle={{ background: '#1a2230', border: '1px solid #2d3a4d' }} />
            <Bar dataKey="dwell" fill="#3b82f6" radius={[6, 6, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
