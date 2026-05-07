import { useQuery } from '@tanstack/react-query'
import {
  ResponsiveContainer, ComposedChart, Bar, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend,
} from 'recharts'
import { TrendingDown, TrendingUp, PlusCircle, MinusCircle } from 'lucide-react'
import { executiveApi } from '../../services/api'

// CostTrendPanel — shared widget for Executive + Engineering Lead dashboards.
// Renders three things:
//   1. Stacked bar of "saving realised" (green) vs "new infra cost" (amber)
//      laid over a line of "total monthly cost" so MoM movement is visible.
//   2. KPI strip: 3-month MoM trend, last-90-d new infra, last-90-d realised
//      savings.
//   3. Two compact tables: what new infra was provisioned, what was optimised.

const fmt = (n) =>
  n == null ? '—' :
  Math.abs(n) >= 1_000_000 ? `$${(n / 1_000_000).toFixed(2)}M` :
  Math.abs(n) >= 1_000     ? `$${(n / 1_000).toFixed(1)}K` :
                             `$${(+n).toFixed(0)}`

const fmtSigned = (n) => (n > 0 ? `+${fmt(n)}` : fmt(n))

function MiniKPI({ icon: Icon, label, value, sub, tone = 'neutral' }) {
  const toneClass = tone === 'good'   ? 'text-emerald-300'
                  : tone === 'bad'    ? 'text-amber-300'
                  : 'text-white'
  return (
    <div className="bg-surface-card border border-surface-border rounded-xl p-4">
      <div className="flex items-center gap-2 text-xs text-gray-500 uppercase tracking-wider mb-1.5">
        <Icon className="w-3.5 h-3.5" /> {label}
      </div>
      <p className={`text-xl font-semibold ${toneClass}`}>{value}</p>
      {sub && <p className="text-xs text-gray-500 mt-0.5">{sub}</p>}
    </div>
  )
}

export default function CostTrendPanel({ months = 14 }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ['cost-trend', months],
    queryFn:  () => executiveApi.getCostTrend(months).then((r) => r.data),
  })

  if (isLoading) {
    return <div className="bg-surface-card border border-surface-border rounded-xl p-6 text-sm text-gray-500">Loading cost trend…</div>
  }
  if (error) {
    return <div className="bg-surface-card border border-surface-border rounded-xl p-6 text-sm text-danger">Failed to load cost trend.</div>
  }

  const monthly       = data?.monthly || []
  const newInfra      = data?.new_infra_detail || []
  const realised      = data?.realised_detail || []
  const summary       = data?.summary || {}
  const trendIsGood   = (summary.avg_mom_delta_pct_3mo ?? 0) <= 0
  const TrendIcon     = trendIsGood ? TrendingDown : TrendingUp

  return (
    <section className="space-y-4">
      <header className="flex items-baseline justify-between">
        <div>
          <h2 className="text-lg font-semibold text-white">Cost trend &amp; new infrastructure</h2>
          <p className="text-xs text-gray-500 mt-0.5 max-w-2xl">
            Month-over-month spend, with realised optimisation savings (green) and new infrastructure
            cost added (amber). Costs may rise even when optimisations succeed — the new-infra panel
            shows what was provisioned so the trend is explainable.
          </p>
        </div>
      </header>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <MiniKPI
          icon={TrendIcon}
          label="3-month MoM trend"
          value={`${(summary.avg_mom_delta_pct_3mo ?? 0).toFixed(1)}%`}
          sub={trendIsGood ? 'Trending down' : 'Trending up'}
          tone={trendIsGood ? 'good' : 'bad'}
        />
        <MiniKPI
          icon={MinusCircle}
          label="Realised savings (90d)"
          value={fmt(summary.total_realised_savings_90d)}
          sub="from implemented optimisations"
          tone="good"
        />
        <MiniKPI
          icon={PlusCircle}
          label="New infra cost (90d)"
          value={fmt(summary.total_new_infra_90d)}
          sub="from newly provisioned resources"
          tone="bad"
        />
        <MiniKPI
          icon={TrendingUp}
          label="Months of history"
          value={summary.months_returned ?? 0}
          sub="hourly-refreshed billing"
        />
      </div>

      <div className="bg-surface-card border border-surface-border rounded-xl p-4">
        <ResponsiveContainer width="100%" height={280}>
          <ComposedChart data={monthly} margin={{ top: 10, right: 16, left: 8, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#2a2d3a" />
            <XAxis dataKey="period" stroke="#6b7280" tick={{ fontSize: 11 }} />
            <YAxis yAxisId="left" stroke="#6b7280" tick={{ fontSize: 11 }} tickFormatter={fmt} />
            <YAxis yAxisId="right" orientation="right" stroke="#6b7280" tick={{ fontSize: 11 }} tickFormatter={fmt} />
            <Tooltip
              contentStyle={{ background: '#1a1d27', border: '1px solid #2a2d3a', fontSize: 12 }}
              formatter={(v, name) => [fmt(v), name]}
            />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <Bar yAxisId="right" dataKey="realised_savings" stackId="delta" fill="#34d39988" name="Realised savings" />
            <Bar yAxisId="right" dataKey="new_infra_cost"   stackId="delta" fill="#fbbf2488" name="New infra cost" />
            <Line yAxisId="left"  type="monotone" dataKey="total_cost" stroke="#818cf8" strokeWidth={2} dot={false} name="Total cost" />
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-surface-card border border-surface-border rounded-xl overflow-hidden">
          <div className="px-4 py-3 border-b border-surface-border flex items-center gap-2">
            <PlusCircle className="w-4 h-4 text-amber-300" />
            <h3 className="text-sm font-semibold text-white">New infrastructure (last 90 days)</h3>
            <span className="text-xs text-gray-500 ml-auto">{newInfra.length} provisioned</span>
          </div>
          {newInfra.length === 0 ? (
            <p className="p-4 text-xs text-gray-500">No new infrastructure provisioned in the last 90 days.</p>
          ) : (
            <div className="overflow-x-auto max-h-72">
              <table className="w-full text-xs">
                <thead className="bg-surface-hover text-gray-500 uppercase">
                  <tr>
                    <th className="px-3 py-2 text-left">When</th>
                    <th className="px-3 py-2 text-left">Resource</th>
                    <th className="px-3 py-2 text-left">Region</th>
                    <th className="px-3 py-2 text-right">+$/mo</th>
                  </tr>
                </thead>
                <tbody>
                  {newInfra.slice(0, 30).map((r, i) => (
                    <tr key={i} className="border-t border-surface-border">
                      <td className="px-3 py-2 text-gray-500">{new Date(r.occurred_at).toLocaleDateString()}</td>
                      <td className="px-3 py-2 text-white font-mono truncate max-w-[14rem]">{r.name}</td>
                      <td className="px-3 py-2 text-gray-400">{r.region}</td>
                      <td className="px-3 py-2 text-right text-amber-300 font-semibold">{fmt(r.monthly_cost)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="bg-surface-card border border-surface-border rounded-xl overflow-hidden">
          <div className="px-4 py-3 border-b border-surface-border flex items-center gap-2">
            <MinusCircle className="w-4 h-4 text-emerald-300" />
            <h3 className="text-sm font-semibold text-white">Realised savings (last 90 days)</h3>
            <span className="text-xs text-gray-500 ml-auto">{realised.length} actions</span>
          </div>
          {realised.length === 0 ? (
            <p className="p-4 text-xs text-gray-500">No optimisation actions captured in the last 90 days.</p>
          ) : (
            <div className="overflow-x-auto max-h-72">
              <table className="w-full text-xs">
                <thead className="bg-surface-hover text-gray-500 uppercase">
                  <tr>
                    <th className="px-3 py-2 text-left">When</th>
                    <th className="px-3 py-2 text-left">Resource</th>
                    <th className="px-3 py-2 text-left">Action</th>
                    <th className="px-3 py-2 text-right">−$/mo</th>
                  </tr>
                </thead>
                <tbody>
                  {realised.slice(0, 30).map((r, i) => (
                    <tr key={i} className="border-t border-surface-border">
                      <td className="px-3 py-2 text-gray-500">{new Date(r.occurred_at).toLocaleDateString()}</td>
                      <td className="px-3 py-2 text-white font-mono truncate max-w-[14rem]">{r.name}</td>
                      <td className="px-3 py-2 text-gray-400">{r.kind.replace(/_/g, ' ')}</td>
                      <td className="px-3 py-2 text-right text-emerald-300 font-semibold">{fmt(r.monthly_saving)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </section>
  )
}
