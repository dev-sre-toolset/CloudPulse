import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  BarChart, Bar, Legend,
} from 'recharts'
import { DollarSign, TrendingDown, Globe, Lightbulb, X, CheckSquare } from 'lucide-react'
import { executiveApi, tasksApi } from '../../services/api'
import MetricCard from '../../components/common/MetricCard'
import LoadingSpinner from '../../components/common/LoadingSpinner'
import ResourceDetailModal from '../../components/ResourceDetailModal'
import TaskCreationModal from '../../components/TaskCreationModal'
import CostTrendPanel from '../../components/CostTrendPanel'

const fmt = (n) => n >= 1_000_000 ? `$${(n/1_000_000).toFixed(1)}M` : n >= 1_000 ? `$${(n/1_000).toFixed(0)}K` : `$${(n||0).toFixed(0)}`

// ── Service Breakdown Modal ────────────────────────────────────────────────────
function ServiceBreakdownModal({ gameTitle, costType, onClose }) {
  const { data, isLoading } = useQuery({
    queryKey:  ['service-breakdown', gameTitle, costType],
    queryFn:   () => executiveApi.getServiceBreakdown({ game_title: gameTitle, cost_type: costType }).then((r) => r.data),
  })

  const services = data?.services || []
  const maxCost  = Math.max(...services.map((s) => s.total_cost), 1)

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
      <div className="bg-surface-card border border-surface-border rounded-2xl w-full max-w-lg mx-4 overflow-hidden">
        <div className="flex items-center justify-between px-5 py-4 border-b border-surface-border">
          <div>
            <h2 className="text-sm font-semibold text-white">{gameTitle} — {costType}</h2>
            <p className="text-xs text-gray-500">Top resources by cost (last 30 days)</p>
          </div>
          <button onClick={onClose} className="text-gray-500 hover:text-white"><X className="w-4 h-4" /></button>
        </div>
        <div className="p-5 max-h-96 overflow-y-auto">
          {isLoading ? (
            <div className="text-gray-500 text-sm text-center py-6">Loading…</div>
          ) : services.length === 0 ? (
            <p className="text-gray-500 text-sm text-center py-6">No data available</p>
          ) : (
            <div className="space-y-3">
              {services.map((s) => (
                <div key={s.resource_id || s.resource_name} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <div>
                      <span className="text-white font-medium">{s.resource_name}</span>
                      <span className="text-gray-500 ml-2 font-mono">{s.resource_type} · {s.region}</span>
                    </div>
                    <span className="text-brand-light font-mono">{fmt(s.total_cost)}</span>
                  </div>
                  <div className="h-1.5 bg-surface rounded-full overflow-hidden">
                    <div className="h-full bg-brand rounded-full transition-all"
                      style={{ width: `${(s.total_cost / maxCost) * 100}%` }} />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

// ── Treemap Cell ───────────────────────────────────────────────────────────────
const TREE_COLORS = ['#6366f1', '#8b5cf6', '#ec4899', '#f97316', '#22c55e', '#0ea5e9', '#f59e0b']

function GameCostBreakdown({ treemap, onCellClick }) {
  if (!treemap?.length) return null
  const total = treemap.reduce((s, g) => s + g.value, 0)
  return (
    <div className="space-y-3">
      {treemap.map((game, gi) => (
        <div key={game.name}>
          <div className="flex items-center justify-between text-xs mb-1.5">
            <span className="text-white font-medium">{game.name}</span>
            <span className="text-gray-400">{fmt(game.value)} ({((game.value/total)*100).toFixed(1)}%)</span>
          </div>
          <div className="flex h-8 rounded-lg overflow-hidden gap-0.5">
            {(game.children || []).map((child, ci) => {
              const width = Math.max((child.value / game.value) * 100, 2)
              return (
                <button
                  key={child.name}
                  title={`${game.name} / ${child.name}: ${fmt(child.value)} — click to drill down`}
                  onClick={() => onCellClick(game.name, child.name)}
                  style={{ width: `${width}%`, background: TREE_COLORS[(gi + ci) % TREE_COLORS.length] }}
                  className="relative group hover:brightness-125 transition-all flex items-center justify-center rounded-sm"
                >
                  {width > 12 && (
                    <span className="text-white text-xs font-medium truncate px-1 opacity-90 group-hover:opacity-100">
                      {child.name}
                    </span>
                  )}
                </button>
              )
            })}
          </div>
        </div>
      ))}
    </div>
  )
}

// ── Budget Gauge ──────────────────────────────────────────────────────────────
function BudgetGauge({ budget }) {
  if (!budget) return null
  const pct = Math.min((budget.mtd_spend / budget.monthly_budget) * 100, 120)
  const color = pct > 100 ? '#ef4444' : pct > 85 ? '#f59e0b' : '#22c55e'
  return (
    <div className="space-y-3 text-xs">
      <div className="flex justify-between text-gray-400">
        <span>MTD Spend</span>
        <span className="text-white font-mono">{fmt(budget.mtd_spend)}</span>
      </div>
      <div className="relative h-3 bg-surface rounded-full overflow-visible">
        <div className="absolute inset-y-0 left-0 rounded-full transition-all" style={{ width: `${Math.min(pct, 100)}%`, background: color }} />
        {pct > 100 && (
          <div className="absolute inset-y-0 right-0 rounded-full bg-red-400/50 transition-all" style={{ width: `${pct - 100}%`, maxWidth: '20%' }} />
        )}
      </div>
      <div className="flex justify-between text-gray-500">
        <span>$0</span>
        <span className="text-white font-medium">Budget: {fmt(budget.monthly_budget)}</span>
      </div>
      <div className="grid grid-cols-2 gap-3 pt-1">
        <div className="bg-surface rounded-lg p-2 border border-surface-border">
          <p className="text-gray-500">Projected EOM</p>
          <p className="text-white font-mono font-medium">{fmt(budget.projected_eom)}</p>
        </div>
        <div className="bg-surface rounded-lg p-2 border border-surface-border">
          <p className="text-gray-500">Variance</p>
          <p className={`font-mono font-medium ${budget.variance_pct > 0 ? 'text-red-400' : 'text-green-400'}`}>
            {budget.variance_pct > 0 ? '+' : ''}{budget.variance_pct?.toFixed(1)}%
          </p>
        </div>
      </div>
    </div>
  )
}

// ── What-if Scenarios ─────────────────────────────────────────────────────────
function WhatIfScenarios({ totalSavings }) {
  const [reservedPct, setReservedPct] = useState(30)
  const onDemandSavingsPerPct = (totalSavings || 50000) / 100 * 0.4
  const additionalSavings = reservedPct * onDemandSavingsPerPct

  return (
    <div className="space-y-4 text-xs">
      <p className="text-gray-400">Adjust assumptions to model potential savings</p>
      <div>
        <div className="flex justify-between mb-2">
          <label className="text-gray-400">Workload on Reserved Instances</label>
          <span className="text-brand-light font-mono font-semibold">{reservedPct}%</span>
        </div>
        <input
          type="range" min={0} max={80} value={reservedPct}
          onChange={(e) => setReservedPct(Number(e.target.value))}
          className="w-full accent-brand"
        />
        <div className="flex justify-between text-gray-600 mt-0.5">
          <span>0%</span><span>80%</span>
        </div>
      </div>
      <div className="bg-surface-hover rounded-lg p-3 border border-surface-border space-y-2">
        <div className="flex justify-between">
          <span className="text-gray-400">Agent Recommendations</span>
          <span className="text-white font-mono">{fmt(totalSavings)}/yr</span>
        </div>
        <div className="flex justify-between">
          <span className="text-gray-400">Reserved Instance Savings</span>
          <span className="text-green-400 font-mono">+{fmt(additionalSavings)}/yr</span>
        </div>
        <div className="border-t border-surface-border pt-2 flex justify-between">
          <span className="text-white font-semibold">Total Projected Savings</span>
          <span className="text-green-400 font-mono font-bold">{fmt(totalSavings + additionalSavings)}/yr</span>
        </div>
      </div>
    </div>
  )
}

// ── Task Summary widget ────────────────────────────────────────────────────────
function TaskSummary() {
  const { data } = useQuery({
    queryKey: ['exec-tasks'],
    queryFn:  () => tasksApi.list({ all: '1' }).then((r) => r.data.tasks),
  })
  const tasks   = data || []
  const total   = tasks.length
  const done    = tasks.filter((t) => t.status === 'done').length
  const overdue = tasks.filter((t) => t.due_date && new Date(t.due_date) < new Date() && t.status !== 'done').length
  const pct     = total > 0 ? Math.round(done / total * 100) : 0

  return (
    <div className="space-y-3 text-xs">
      <div className="grid grid-cols-3 gap-2">
        {[
          { label: 'Total',   value: total,   color: 'text-white' },
          { label: 'Done',    value: done,    color: 'text-green-400' },
          { label: 'Overdue', value: overdue, color: 'text-red-400' },
        ].map(({ label, value, color }) => (
          <div key={label} className="bg-surface-hover rounded-lg p-2 border border-surface-border text-center">
            <p className={`text-lg font-bold ${color}`}>{value}</p>
            <p className="text-gray-500">{label}</p>
          </div>
        ))}
      </div>
      {total > 0 && (
        <div>
          <div className="flex justify-between text-gray-400 mb-1">
            <span>Team Completion</span><span className="font-mono">{pct}%</span>
          </div>
          <div className="h-2 bg-surface rounded-full overflow-hidden">
            <div className="h-full bg-green-500 rounded-full" style={{ width: `${pct}%` }} />
          </div>
        </div>
      )}
    </div>
  )
}

// ── Main Dashboard ─────────────────────────────────────────────────────────────
export default function ExecutiveDashboard() {
  const [selectedResource, setSelectedResource] = useState(null)
  const [breakdown, setBreakdown]               = useState(null) // { gameTitle, costType }
  const [createTask, setCreateTask]             = useState(null)

  const { data, isLoading, error } = useQuery({
    queryKey: ['executive'],
    queryFn:  () => executiveApi.getDashboard().then((r) => r.data),
  })

  if (isLoading) return <LoadingSpinner text="Loading executive data…" />
  if (error)     return <div className="text-red-400 p-4">Error: {error.message}</div>

  const {
    forecast_data, cost_allocation_treemap, regional_scorecard,
    budget, top_savings_summaries, total_projected_annual_savings, egress_breakdown,
  } = data

  // Support both flat array and historical/forecast split shapes from the API
  const combinedChart = Array.isArray(forecast_data)
    ? forecast_data
    : [
        ...(forecast_data?.historical || []).map((d) => ({ ...d, type: 'actual' })),
        ...(forecast_data?.forecast   || []).map((d) => ({ ...d, type: 'forecast' })),
      ]

  const chartData = combinedChart.map((d) => ({
    ...d,
    monthLabel: d.month || d.period || d.date,
    actual:   d.actual_cost   != null ? +d.actual_cost   : d.actual   != null ? +d.actual   : null,
    forecast: d.forecast_cost != null ? +d.forecast_cost : d.forecast != null ? +d.forecast : null,
    upper:    d.upper != null ? +d.upper : null,
    lower:    d.lower != null ? +d.lower : null,
  }))

  return (
    <div className="space-y-6">
      {breakdown && (
        <ServiceBreakdownModal
          gameTitle={breakdown.gameTitle}
          costType={breakdown.costType}
          onClose={() => setBreakdown(null)}
        />
      )}
      {selectedResource && (
        <ResourceDetailModal
          resourceId={selectedResource.id}
          initialTab={selectedResource.tab || 'overview'}
          onClose={() => setSelectedResource(null)}
          onCreateTask={(prefill) => { setSelectedResource(null); setCreateTask(prefill) }}
        />
      )}
      {createTask && (
        <TaskCreationModal prefill={createTask} onClose={() => setCreateTask(null)} />
      )}

      {/* KPI Row */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard title="Current Monthly Spend"    icon={DollarSign}  value={fmt(budget?.mtd_spend ?? forecast_data?.current_monthly_spend)}  color="brand" />
        <MetricCard title="Projected Annual Savings" icon={TrendingDown} value={fmt(total_projected_annual_savings)}  sub="If all recommendations applied" color="success" />
        <MetricCard title="Open Opportunities"       icon={Lightbulb}   value={top_savings_summaries?.length ?? '—'} sub="CCOA recommendations"           color="warning" />
        <MetricCard title="Regions Monitored"        icon={Globe}       value={regional_scorecard?.length ?? '—'}    sub="Active cloud regions"           color="info" />
      </div>

      {/* Month-over-month cost trend + new infra panel */}
      <CostTrendPanel months={14} />

      {/* Spend Forecast */}
      <div className="bg-surface-card border border-surface-border rounded-xl p-5">
        <h2 className="text-sm font-semibold text-white mb-4">Historical &amp; 12-Month Forecasted Cloud Spend</h2>
        <ResponsiveContainer width="100%" height={260}>
          <AreaChart data={chartData}>
            <defs>
              <linearGradient id="colorActual" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%"  stopColor="#6366f1" stopOpacity={0.3} />
                <stop offset="95%" stopColor="#6366f1" stopOpacity={0} />
              </linearGradient>
              <linearGradient id="colorForecast" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%"  stopColor="#f59e0b" stopOpacity={0.2} />
                <stop offset="95%" stopColor="#f59e0b" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#2a2d3a" />
            <XAxis dataKey="monthLabel" stroke="#4b5563" tick={{ fontSize: 10 }} interval={2} />
            <YAxis stroke="#4b5563" tick={{ fontSize: 11 }} tickFormatter={(v) => fmt(v)} />
            <Tooltip
              contentStyle={{ background: '#1a1d27', border: '1px solid #2a2d3a' }}
              formatter={(v, n) => [fmt(v), n]}
            />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <Area type="monotone" dataKey="actual"   name="Actual"   stroke="#6366f1" fill="url(#colorActual)"   strokeWidth={2} dot={false} connectNulls />
            <Area type="monotone" dataKey="forecast" name="Forecast" stroke="#f59e0b" fill="url(#colorForecast)" strokeWidth={2} dot={false} strokeDasharray="5 3" connectNulls />
            <Area type="monotone" dataKey="upper"    name="Upper CI" stroke="#f59e0b" fill="none"                strokeWidth={1} dot={false} strokeDasharray="2 4" opacity={0.4} connectNulls />
            <Area type="monotone" dataKey="lower"    name="Lower CI" stroke="#f59e0b" fill="none"                strokeWidth={1} dot={false} strokeDasharray="2 4" opacity={0.4} connectNulls />
          </AreaChart>
        </ResponsiveContainer>
      </div>

      {/* Treemap + Budget */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 bg-surface-card border border-surface-border rounded-xl p-5">
          <h2 className="text-sm font-semibold text-white mb-1">Cost Allocation by Game Title</h2>
          <p className="text-xs text-gray-500 mb-4">Click any segment to see top resources contributing to that cost</p>
          <GameCostBreakdown
            treemap={cost_allocation_treemap}
            onCellClick={(gameTitle, costType) => setBreakdown({ gameTitle, costType })}
          />
        </div>
        <div className="bg-surface-card border border-surface-border rounded-xl p-5">
          <h2 className="text-sm font-semibold text-white mb-4">Budget vs. Actual</h2>
          <BudgetGauge budget={budget} />
        </div>
      </div>

      {/* What-if + Task Summary + Top Savings */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="bg-surface-card border border-surface-border rounded-xl p-5">
          <h2 className="text-sm font-semibold text-white mb-4">What-if Scenarios</h2>
          <WhatIfScenarios totalSavings={total_projected_annual_savings} />
        </div>
        <div className="bg-surface-card border border-surface-border rounded-xl p-5">
          <h2 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
            <CheckSquare className="w-4 h-4 text-brand-light" />
            Team Task Summary
          </h2>
          <TaskSummary />
        </div>
        <div className="bg-surface-card border border-surface-border rounded-xl p-5">
          <h2 className="text-sm font-semibold text-white mb-3">Top Strategic Savings Opportunities</h2>
          <p className="text-xs text-gray-500 mb-3">
            Total potential: <span className="text-success font-mono">{fmt(total_projected_annual_savings)}/yr</span>
          </p>
          <div className="space-y-3">
            {(top_savings_summaries || []).map((rec, i) => (
              <div key={rec.rec_id} className="flex gap-3">
                <span className="text-2xl font-bold text-surface-border shrink-0 w-6 text-center">{i + 1}</span>
                <div className="min-w-0">
                  <p className="text-xs text-white font-medium leading-snug">{rec.title}</p>
                  <p className="text-xs text-green-400 font-mono mt-0.5">{fmt(rec.potential_savings)}/yr</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Regional Scorecard */}
      <div className="bg-surface-card border border-surface-border rounded-xl p-5">
        <h2 className="text-sm font-semibold text-white mb-1">Regional Efficiency Scorecard</h2>
        <p className="text-xs text-gray-500 mb-3">
          30-day spend, average daily network throughput, and total provisioned disk per region (broken down by category).
        </p>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="text-gray-500 border-b border-surface-border">
                <th className="text-left pb-2">Region</th>
                <th className="text-right pb-2">30d Cost</th>
                <th className="text-right pb-2">Avg Ingress (GB/day)</th>
                <th className="text-right pb-2">Avg Egress (GB/day)</th>
                <th className="text-right pb-2">Total Disk (GB)</th>
                <th className="text-left pb-2 pl-4">Disk by Category</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-surface-border">
              {(regional_scorecard || []).map((r) => {
                const breakdown = r.disk_by_category || {}
                const cats = Object.entries(breakdown).sort((a, b) => b[1] - a[1])
                return (
                  <tr key={r.region} className="hover:bg-surface-hover transition-colors">
                    <td className="py-2 pr-4 text-white font-mono">{r.region}</td>
                    <td className="py-2 pr-4 text-right text-white">{fmt(r.cost)}</td>
                    <td className="py-2 pr-4 text-right font-mono text-sky-300">
                      {(r.avg_ingress_gb_day ?? 0).toLocaleString()}
                    </td>
                    <td className="py-2 pr-4 text-right font-mono text-amber-300">
                      {(r.avg_egress_gb_day ?? 0).toLocaleString()}
                    </td>
                    <td className="py-2 pr-4 text-right font-mono text-white">
                      {(r.total_disk_gb ?? 0).toLocaleString()}
                    </td>
                    <td className="py-2 pl-4">
                      <div className="flex flex-wrap gap-1">
                        {cats.length === 0 && <span className="text-gray-600">—</span>}
                        {cats.map(([cat, gb]) => (
                          <span key={cat} className="text-[10px] bg-surface-hover border border-surface-border rounded px-1.5 py-0.5 text-gray-300">
                            <span className="text-gray-500">{cat}:</span>{' '}
                            <span className="font-mono">{gb.toLocaleString()} GB</span>
                          </span>
                        ))}
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Egress Breakdown */}
      {egress_breakdown?.length > 0 && (
        <div className="bg-surface-card border border-surface-border rounded-xl p-5">
          <h2 className="text-sm font-semibold text-white mb-4">Regional Egress Cost Breakdown (30d)</h2>
          <ResponsiveContainer width="100%" height={200}>
            <BarChart data={egress_breakdown} layout="vertical">
              <CartesianGrid strokeDasharray="3 3" stroke="#2a2d3a" />
              <XAxis type="number" stroke="#4b5563" tick={{ fontSize: 10 }} tickFormatter={(v) => fmt(v)} />
              <YAxis type="category" dataKey="region" stroke="#4b5563" tick={{ fontSize: 10 }} width={100} />
              <Tooltip contentStyle={{ background: '#1a1d27', border: '1px solid #2a2d3a' }}
                formatter={(v) => [fmt(v), 'Egress Cost']} />
              <Bar dataKey="egress_cost" name="Egress Cost" fill="#6366f1" radius={[0, 3, 3, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  )
}
