// Conversion funnel from /funnel: Entry → Zone Visit → Billing Queue → Purchase.
import {
  Bar, BarChart, CartesianGrid, Cell, LabelList, ResponsiveContainer,
  Tooltip, XAxis, YAxis,
} from 'recharts'

const COLORS = ['#3b82f6', '#6366f1', '#a855f7', '#22c55e']

export default function FunnelChart({ funnel }) {
  const stages = funnel?.stages || []
  const data = stages.map((s, i) => ({
    stage: s.stage.replace('_', ' '),
    count: s.count,
    drop: s.drop_off_pct_from_prev,
    fill: COLORS[i % COLORS.length],
  }))

  return (
    <div className="card">
      <h2>
        Conversion Funnel
        {funnel ? ` · ${funnel.overall_conversion_pct}% overall` : ''}
      </h2>
      {data.length === 0 ? (
        <div className="empty">No funnel data yet…</div>
      ) : (
        <ResponsiveContainer width="100%" height={240}>
          <BarChart data={data} layout="vertical"
                    margin={{ left: 20, right: 30 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#2d3a4d" />
            <XAxis type="number" stroke="#8b98a9" fontSize={11} />
            <YAxis type="category" dataKey="stage" stroke="#8b98a9"
                   fontSize={12} width={90} />
            <Tooltip contentStyle={{ background: '#1a2230', border: '1px solid #2d3a4d' }}
                     formatter={(v, n, p) => [`${v} (drop ${p.payload.drop}%)`, 'sessions']} />
            <Bar dataKey="count" radius={[0, 6, 6, 0]}>
              {data.map((d, i) => <Cell key={i} fill={d.fill} />)}
              <LabelList dataKey="count" position="right" fill="#e6edf3" />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
