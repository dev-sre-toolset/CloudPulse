import { useQuery } from '@tanstack/react-query'
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, Legend,
} from 'recharts'
import {
  DollarSign, TrendingDown, Cpu, Package,
  Zap, AlertCircle,
} from 'lucide-react'
import { executiveApi } from '../../services/api'
import MetricCard from '../../components/common/MetricCard'
import LoadingSpinner from '../../components/common/LoadingSpinner'

const fmt = (n) =>
  n >= 1_000_000
    ? `$${(n / 1_000_000).toFixed(1)}M`
    : n >= 1_000
    ? `$${(n / 1_000).toFixed(0)}K`
    : `$${(n || 0).toFixed(0)}`

const RISK_STYLES = {
  low:    { pill: 'bg-green-900/50 text-green-400 border border-green-800',  label: 'Low Risk' },
  medium: { pill: 'bg-amber-900/50  text-amber-400  border border-amber-800', label: 'Medium Risk' },
  high:   { pill: 'bg-red-900/50    text-red-400    border border-red-800',   label: 'High Risk' },
}

// ── CUD Info Card ──────────────────────────────────────────────────────────────
function CudInfoCard({ label, value, sub, accent = 'text-brand-light' }) {
  return (
    <div className="bg-surface-card border border-surface-border rounded-xl p-5 flex flex-col gap-1">
      <p className="text-xs text-gray-500 uppercase tracking-wider">{label}</p>
      <p className={`text-2xl font-bold ${accent}`}>{value}</p>
      {sub && <p className="text-xs text-gray-500">{sub}</p>}
    </div>
  )
}

// ── What-If Scenario Card ──────────────────────────────────────────────────────
function ScenarioCard({ scenario }) {
  const risk = (scenario.risk || 'low').toLowerCase()
  const riskStyle = RISK_STYLES[risk] || RISK_STYLES.low
  return (
    <div className="bg-surface-card border border-surface-border rounded-xl p-5 flex flex-col gap-3">
      <div className="flex items-start justify-between gap-3">
        <p className="text-sm font-semibold text-white leading-snug">{scenario.scenario}</p>
        <span className={`text-xs px-2 py-0.5 rounded-full font-medium shrink-0 ${riskStyle.pill}`}>
          {riskStyle.label}
        </span>
      </div>
      <p className="text-xs text-gray-400 leading-relaxed">{scenario.description}</p>
      <div className="flex items-end justify-between mt-auto pt-2 border-t border-surface-border">
        <div>
          <p className="text-xs text-gray-500 mb-0.5">Annual Savings</p>
          <p className="text-xl font-bold text-success">{fmt(scenario.annual_savings)}</p>
        </div>
        {scenario.effort && (
          <span className="text-xs bg-surface-hover border border-surface-border text-gray-400 px-2 py-1 rounded-lg">
            {scenario.effort}
          </span>
        )}
      </div>
    </div>
  )
}

// ── Custom Tooltip for Bar Chart ───────────────────────────────────────────────
function GameChartTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  return (
    <div className="bg-surface-card border border-surface-border rounded-lg p-3 text-xs shadow-xl">
      <p className="text-white font-semibold mb-2">{label}</p>
      {payload.map((p) => (
        <div key={p.dataKey} className="flex items-center gap-2">
          <span className="w-2 h-2 rounded-full shrink-0" style={{ background: p.fill }} />
          <span className="text-gray-400">{p.name}:</span>
          <span className="text-white font-mono">{fmt(p.value)}</span>
        </div>
      ))}
    </div>
  )
}

// ── Main Page ──────────────────────────────────────────────────────────────────
export default function SavingsPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ['executive-savings'],
    queryFn:  () => executiveApi.getSavings().then((r) => r.data),
    staleTime: 5 * 60 * 1000,
  })

  if (isLoading) return <LoadingSpinner text="Loading savings analysis…" />
  if (error) {
    return (
      <div className="flex items-center gap-3 text-red-400 bg-red-900/20 border border-red-800 rounded-xl p-4">
        <AlertCircle className="w-5 h-5 shrink-0" />
        <span className="text-sm">Failed to load savings data: {error.message}</span>
      </div>
    )
  }

  const s   = data?.summary                || {}
  const cud = data?.committed_use_discount || {}
  const byGame     = data?.strategic_by_game        || []
  const scenarios  = data?.what_if_scenarios         || []
  const candidates = data?.modernisation_candidates  || []

  // Truncate modernisation candidates to 20 rows max
  const visibleCandidates = candidates.slice(0, 20)

  // Chart data: recharts horizontal bar needs numeric X
  const chartData = byGame.map((g) => ({
    game:              g.game,
    'Monthly Cost':    g.monthly_cost,
    'Saving Opportunity': g.saving_opportunity,
  }))

  // Dynamic chart height — at least 260, grows with entries
  const chartHeight = Math.max(260, byGame.length * 52)

  return (
    <div className="flex flex-col gap-6">

      {/* ── Page Header ── */}
      <div className="flex items-center gap-3">
        <div className="p-2 bg-surface-card border border-surface-border rounded-lg text-brand-light">
          <DollarSign className="w-5 h-5" />
        </div>
        <div>
          <h1 className="text-xl font-bold text-white">Saving Opportunities</h1>
          <p className="text-xs text-gray-500 mt-0.5">Identified annual savings across committed use, modernisation, and idle resources</p>
        </div>
      </div>

      {/* ── KPI Row ── */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          title="Total Identified Savings"
          icon={DollarSign}
          value={fmt(s.total_identified_annual_savings)}
          sub="Annual, if all applied"
          color="success"
        />
        <MetricCard
          title="CUD Opportunity (1yr)"
          icon={TrendingDown}
          value={fmt(s.cud_opportunity)}
          sub="Committed use discount"
          color="brand"
        />
        <MetricCard
          title="Modernisation Savings"
          icon={Cpu}
          value={fmt(s.modernisation_savings)}
          sub="Instance right-sizing"
          color="info"
        />
        <MetricCard
          title="Unused Infra Savings"
          icon={Package}
          value={fmt(s.unused_infra_savings)}
          sub={`${data?.idle_resource_count ?? 0} idle resources`}
          color="warning"
        />
      </div>

      {/* ── Savings by Category ── */}
      {(data?.savings_by_category || []).length > 0 && (
        <section className="pt-2">
          <div className="flex items-center gap-2 mb-4 pb-3 border-b border-surface-border">
            <TrendingDown className="w-4 h-4 text-brand-light" />
            <h2 className="text-sm font-semibold text-white">Savings by Category</h2>
            <span className="ml-auto text-xs text-gray-500">{(data.savings_by_category || []).length} categories</span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {(data.savings_by_category || []).sort((a, b) => b.annual_savings - a.annual_savings).map(c => {
              const labels = {
                managed_scaling:       'Managed Services Scaling',
                instance_optimization: 'Instance Optimisation',
                storage_management:    'Storage Management',
                network_optimization:  'Network Optimisations',
                commitment:            'Commitment Discounts',
                automation:            'Schedule-Based Automation',
                security:              'Security Fixes',
                observability:         'Observability Cost',
                other:                 'Other',
              }
              const colors = {
                managed_scaling:       'bg-blue-500/70',
                instance_optimization: 'bg-purple-500/70',
                storage_management:    'bg-green-500/70',
                network_optimization:  'bg-amber-500/70',
                commitment:            'bg-cyan-500/70',
                automation:            'bg-pink-500/70',
                security:              'bg-red-500/70',
                observability:         'bg-gray-500/70',
                other:                 'bg-gray-600/70',
              }
              const total = (data.savings_by_category || []).reduce((sum, x) => sum + x.annual_savings, 0) || 1
              const pct = (c.annual_savings / total) * 100
              return (
                <div key={c.category} className="bg-surface-card border border-surface-border rounded-xl p-4">
                  <p className="text-xs text-gray-500 uppercase tracking-wider mb-1">{labels[c.category] || c.category}</p>
                  <p className="text-xl font-bold text-white">{fmt(c.annual_savings)}</p>
                  <p className="text-xs text-gray-500 mt-0.5">{c.count} opportunit{c.count === 1 ? 'y' : 'ies'} · {pct.toFixed(0)}% of total</p>
                  <div className="h-2 rounded bg-surface-hover overflow-hidden mt-2">
                    <div className={`h-full ${colors[c.category] || 'bg-gray-500/70'}`} style={{ width: `${pct}%` }} />
                  </div>
                </div>
              )
            })}
          </div>
        </section>
      )}

      {/* ── Committed Use Discount ── */}
      <section className="pt-2">
        <div className="flex items-center gap-2 mb-4 pb-3 border-b border-surface-border">
          <Zap className="w-4 h-4 text-brand-light" />
          <h2 className="text-sm font-semibold text-white">Committed Use Discount</h2>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <CudInfoCard
            label="Projected Annual Spend"
            value={fmt(cud.projected_annual_spend)}
            sub={`Avg ${fmt(cud.avg_monthly_spend)} / month`}
            accent="text-white"
          />
          <CudInfoCard
            label="1-Year CUD Savings (≈20%)"
            value={fmt(cud.savings_1yr)}
            sub="Based on projected spend"
            accent="text-success"
          />
          <CudInfoCard
            label="3-Year CUD Savings (≈37%)"
            value={fmt(cud.savings_3yr)}
            sub={`${cud.eligible_pct ?? 65}% of spend eligible`}
            accent="text-brand-light"
          />
        </div>
      </section>

      {/* ── What-If Scenarios ── */}
      {scenarios.length > 0 && (
        <section className="pt-2">
          <div className="flex items-center gap-2 mb-4 pb-3 border-b border-surface-border">
            <TrendingDown className="w-4 h-4 text-brand-light" />
            <h2 className="text-sm font-semibold text-white">What-If Scenarios</h2>
            <span className="ml-auto text-xs text-gray-500">{scenarios.length} scenario{scenarios.length !== 1 ? 's' : ''}</span>
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {scenarios.map((sc, i) => (
              <ScenarioCard key={sc.scenario ?? i} scenario={sc} />
            ))}
          </div>
        </section>
      )}

      {/* ── Strategic Savings by Game Title ── */}
      {byGame.length > 0 && (
        <section className="pt-2">
          <div className="flex items-center gap-2 mb-4 pb-3 border-b border-surface-border">
            <DollarSign className="w-4 h-4 text-brand-light" />
            <h2 className="text-sm font-semibold text-white">Strategic Savings by Game Title</h2>
          </div>
          <div className="bg-surface-card border border-surface-border rounded-xl p-5">
            <ResponsiveContainer width="100%" height={chartHeight}>
              <BarChart
                data={chartData}
                layout="vertical"
                margin={{ top: 4, right: 24, left: 0, bottom: 4 }}
                barCategoryGap="28%"
                barGap={4}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#2a2d3a" horizontal={false} />
                <XAxis
                  type="number"
                  stroke="#4b5563"
                  tick={{ fontSize: 10 }}
                  tickFormatter={(v) => fmt(v)}
                />
                <YAxis
                  type="category"
                  dataKey="game"
                  stroke="#4b5563"
                  tick={{ fontSize: 11, fill: '#9ca3af' }}
                  width={130}
                />
                <Tooltip content={<GameChartTooltip />} cursor={{ fill: '#ffffff08' }} />
                <Legend
                  wrapperStyle={{ fontSize: 11, paddingTop: 12 }}
                  iconType="circle"
                  iconSize={8}
                />
                <Bar dataKey="Monthly Cost"       fill="#6366f1" radius={[0, 3, 3, 0]} maxBarSize={18} />
                <Bar dataKey="Saving Opportunity" fill="#22c55e" radius={[0, 3, 3, 0]} maxBarSize={18} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
      )}

      {/* ── Modernisation Opportunities ── */}
      {candidates.length > 0 && (
        <section className="pt-2">
          <div className="flex items-center gap-2 mb-4 pb-3 border-b border-surface-border">
            <Cpu className="w-4 h-4 text-brand-light" />
            <h2 className="text-sm font-semibold text-white">Modernisation Opportunities</h2>
            {candidates.length > 20 && (
              <span className="ml-auto text-xs text-gray-500">Showing 20 of {candidates.length}</span>
            )}
          </div>
          <div className="bg-surface-card border border-surface-border rounded-xl overflow-hidden">
            <div className="overflow-x-auto max-h-[520px] overflow-y-auto">
              <table className="w-full text-xs">
                <thead className="sticky top-0 z-10 bg-surface-card border-b border-surface-border">
                  <tr className="text-gray-500">
                    <th className="text-left px-5 py-3 font-medium">Instance</th>
                    <th className="text-left px-4 py-3 font-medium">Region</th>
                    <th className="text-left px-4 py-3 font-medium">Current → Recommended</th>
                    <th className="text-right px-4 py-3 font-medium">Annual Savings</th>
                    <th className="text-left px-5 py-3 font-medium">Note</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-surface-border">
                  {visibleCandidates.map((c, i) => (
                    <tr key={c.name ?? i} className="hover:bg-surface-hover transition-colors">
                      <td className="px-5 py-3 text-white font-mono font-medium truncate max-w-[180px]">
                        {c.name}
                      </td>
                      <td className="px-4 py-3 text-gray-400 font-mono">{c.region}</td>
                      <td className="px-4 py-3">
                        <span className="text-gray-400">{c.current_type}</span>
                        <span className="text-gray-600 mx-2">→</span>
                        <span className="text-brand-light font-medium">{c.recommended_type}</span>
                      </td>
                      <td className="px-4 py-3 text-right text-success font-mono font-semibold">
                        {fmt(c.annual_savings)}
                      </td>
                      <td className="px-5 py-3 text-gray-400 max-w-[260px] truncate" title={c.perf_note}>
                        {c.perf_note}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {candidates.length === 0 && (
              <p className="text-sm text-gray-500 text-center py-8">No modernisation candidates identified.</p>
            )}
          </div>
        </section>
      )}

    </div>
  )
}
