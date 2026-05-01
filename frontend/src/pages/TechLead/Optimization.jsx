import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Wrench, Trash2, Gauge, Layers, Calendar, Network,
  DollarSign, TrendingDown, ChevronDown, ChevronUp,
} from 'lucide-react'
import { techleadApi } from '../../services/api'
import MetricCard from '../../components/common/MetricCard'
import LoadingSpinner from '../../components/common/LoadingSpinner'

const fmt = (n) =>
  n == null ? '—' :
  n >= 1_000_000 ? `$${(n / 1_000_000).toFixed(1)}M` :
  n >= 1_000     ? `$${(n / 1_000).toFixed(1)}K` :
                   `$${(+n).toFixed(0)}`

const THEME_ICONS = {
  consolidate_and_shutdown:   Trash2,
  rightsize_and_autoscale:    Gauge,
  tier_and_commitment:        Layers,
  schedule_and_automate:      Calendar,
  architectural_rearrangement: Network,
}

const SEV_COLORS = {
  critical: 'text-red-400',
  high:     'text-orange-400',
  medium:   'text-amber-400',
  low:      'text-blue-400',
  info:     'text-gray-500',
}

export default function Optimization() {
  const { data, isLoading, error } = useQuery({
    queryKey: ['techlead-optimization'],
    queryFn: () => techleadApi.getOptimization().then((r) => r.data),
  })
  const [expanded, setExpanded] = useState(null)

  if (isLoading) return <LoadingSpinner text="Grouping optimization opportunities…" />
  if (error)     return <div className="text-danger p-6">Failed to load optimization themes.</div>

  const { summary = {}, themes = [] } = data || {}
  const pct = summary.savings_pct_of_spend ?? 0
  const realistic = pct <= 40

  return (
    <div className="p-6 space-y-6">
      <header>
        <h1 className="text-2xl font-bold text-white">Optimization Opportunities</h1>
        <p className="text-gray-400 text-sm max-w-3xl">
          Architectural rearrangements grouped into work-packages an Engineering Lead can scope as sprints.
          Enterprise defaults already follow best practices, so realistic savings ceiling is{' '}
          <span className="text-emerald-300 font-medium">30-40% of annual spend</span>.
        </p>
      </header>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard title="Total Opportunities"    value={summary.total_recommendations ?? 0} sub="across themes"        icon={Wrench}       color="info" />
        <MetricCard title="Annual Savings"         value={fmt(summary.total_annual_savings)}   sub="if all adopted"      icon={TrendingDown} color="success" />
        <MetricCard title="Annual Spend Baseline"  value={fmt(summary.annual_spend_baseline)}  sub="last 365 days"       icon={DollarSign}   color="brand" />
        <MetricCard
          title="Savings % of Spend"
          value={`${pct}%`}
          sub={realistic ? 'within enterprise-realistic band' : 'above 40% — review seed/thresholds'}
          icon={Gauge}
          color={realistic ? 'success' : 'warning'}
        />
      </div>

      {/* Themes */}
      <div className="space-y-4">
        {themes.map((t) => {
          const Icon = THEME_ICONS[t.key] || Wrench
          const isOpen = expanded === t.key
          return (
            <section key={t.key} className="bg-surface-card border border-surface-border rounded-xl overflow-hidden">
              <button
                onClick={() => setExpanded(isOpen ? null : t.key)}
                className="w-full flex items-center gap-4 p-5 text-left hover:bg-surface-hover transition-colors"
              >
                <div className="shrink-0 p-2.5 rounded-lg bg-surface-hover text-brand-light">
                  <Icon className="w-5 h-5" />
                </div>
                <div className="flex-1 min-w-0">
                  <h2 className="text-base font-semibold text-white">{t.label}</h2>
                  <p className="text-xs text-gray-400 mt-1 leading-snug max-w-3xl">{t.description}</p>
                </div>
                <div className="shrink-0 flex items-center gap-4">
                  <div className="text-right">
                    <p className="text-[11px] uppercase tracking-wide text-gray-500">Annual</p>
                    <p className="text-lg font-bold text-success">{fmt(t.total_savings_annual)}</p>
                  </div>
                  <div className="text-right">
                    <p className="text-[11px] uppercase tracking-wide text-gray-500">Items</p>
                    <p className="text-lg font-bold text-white">{t.count}</p>
                  </div>
                  {isOpen ? <ChevronUp className="w-5 h-5 text-gray-500" /> : <ChevronDown className="w-5 h-5 text-gray-500" />}
                </div>
              </button>

              {isOpen && (
                <div className="border-t border-surface-border">
                  {t.top_recs.length === 0 ? (
                    <p className="p-5 text-sm text-gray-500">No open recommendations in this theme.</p>
                  ) : (
                    <table className="w-full text-sm">
                      <thead className="bg-surface text-xs text-gray-500 uppercase">
                        <tr>
                          <th className="px-4 py-2 text-left">Recommendation</th>
                          <th className="px-4 py-2 text-left">Category</th>
                          <th className="px-4 py-2 text-left">Severity</th>
                          <th className="px-4 py-2 text-right">Annual Savings</th>
                        </tr>
                      </thead>
                      <tbody>
                        {t.top_recs.map((r) => (
                          <tr key={r.rec_id} className="border-t border-surface-border hover:bg-surface-hover align-top">
                            <td className="px-4 py-3 text-white">
                              <p className="font-medium">{r.title}</p>
                              <p className="text-xs text-gray-500 mt-1 line-clamp-2">{r.description}</p>
                            </td>
                            <td className="px-4 py-3 text-xs text-gray-400 font-mono">
                              {r.category}
                              {r.subcategory && <span className="text-gray-600"> / {r.subcategory}</span>}
                            </td>
                            <td className={`px-4 py-3 text-xs font-semibold uppercase ${SEV_COLORS[r.severity] || SEV_COLORS.info}`}>
                              {r.severity}
                            </td>
                            <td className="px-4 py-3 text-right text-success font-semibold">{fmt(r.annual_savings)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </div>
              )}
            </section>
          )
        })}
      </div>
    </div>
  )
}
