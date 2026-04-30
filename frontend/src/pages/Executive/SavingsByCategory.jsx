import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { ResponsiveContainer, PieChart, Pie, Cell, Tooltip, Legend } from 'recharts'
import { PieChart as PieIcon, TrendingDown, Zap } from 'lucide-react'
import { executiveApi, recsApi } from '../../services/api'
import MetricCard from '../../components/common/MetricCard'
import SeverityBadge from '../../components/common/SeverityBadge'
import LoadingSpinner from '../../components/common/LoadingSpinner'

const fmt = (n) => n == null ? '—' : n >= 1_000_000 ? `$${(n / 1_000_000).toFixed(1)}M` : n >= 1_000 ? `$${(n / 1_000).toFixed(1)}K` : `$${(+n).toFixed(0)}`

const CATEGORY_LABELS = {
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

const CATEGORY_COLORS = {
  managed_scaling:       '#3b82f6',
  instance_optimization: '#8b5cf6',
  storage_management:    '#10b981',
  network_optimization:  '#f59e0b',
  commitment:            '#06b6d4',
  automation:            '#ec4899',
  security:              '#ef4444',
  observability:         '#6b7280',
  other:                 '#4b5563',
}

export default function SavingsByCategory() {
  const { data: savings, isLoading } = useQuery({
    queryKey: ['executive-savings'],
    queryFn: () => executiveApi.getSavings().then(r => r.data),
  })
  const [selected, setSelected] = useState(null)

  const { data: recs } = useQuery({
    queryKey: ['recs-by-category', selected],
    queryFn: () => recsApi.list({ category: selected, status: 'new' }).then(r => r.data),
    enabled: !!selected,
  })

  if (isLoading) return <LoadingSpinner message="Loading savings by category…" />

  const s = savings || {}
  const byCat = (s.savings_by_category || [])
    .map(c => ({ ...c, label: CATEGORY_LABELS[c.category] || c.category }))
    .sort((a, b) => b.annual_savings - a.annual_savings)
  const total = byCat.reduce((sum, c) => sum + c.annual_savings, 0)

  const bySub = (s.savings_by_subcategory || [])
    .filter(x => !selected || x.category === selected)
    .sort((a, b) => b.annual_savings - a.annual_savings)

  return (
    <div className="p-6 space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Savings by Category</h1>
        <p className="text-gray-400 text-sm">Break down identified savings across the 4 core optimisation buckets plus commitment, automation, and security</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-4 gap-4">
        <MetricCard title="Total Identified Savings" value={fmt(total)} sub="annualised" icon={TrendingDown} color="success" />
        {byCat.slice(0, 3).map(c => (
          <MetricCard
            key={c.category}
            title={c.label}
            value={fmt(c.annual_savings)}
            sub={`${c.count} opportunity${c.count === 1 ? '' : 'ies'}`}
            icon={Zap}
            color={c.category === 'storage_management' ? 'info' :
                   c.category === 'network_optimization' ? 'warning' :
                   c.category === 'managed_scaling' ? 'brand' : 'success'}
            action={{ label: 'Drill down', onClick: () => setSelected(c.category) }}
          />
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-surface-card border border-surface-border rounded-xl p-4">
          <h3 className="text-sm font-semibold text-white mb-3 flex items-center gap-2"><PieIcon className="w-4 h-4" /> Savings distribution</h3>
          <ResponsiveContainer width="100%" height={340}>
            <PieChart>
              <Pie
                data={byCat}
                dataKey="annual_savings"
                nameKey="label"
                cx="50%"
                cy="50%"
                outerRadius={120}
                onClick={(entry) => setSelected(entry.category)}
                label={({ percent, label }) => percent > 0.05 ? label : ''}
              >
                {byCat.map(c => <Cell key={c.category} fill={CATEGORY_COLORS[c.category] || '#6b7280'} />)}
              </Pie>
              <Tooltip formatter={(v) => fmt(v)} contentStyle={{ backgroundColor: '#1a1f2e', border: '1px solid #2a3142' }} />
              <Legend wrapperStyle={{ fontSize: '11px' }} />
            </PieChart>
          </ResponsiveContainer>
        </div>

        <div className="bg-surface-card border border-surface-border rounded-xl p-4">
          <h3 className="text-sm font-semibold text-white mb-3">
            Sub-category breakdown {selected && <span className="text-gray-400 font-normal">— {CATEGORY_LABELS[selected]}</span>}
            {selected && <button onClick={() => setSelected(null)} className="ml-3 text-xs text-brand-light hover:underline">clear filter</button>}
          </h3>
          <div className="space-y-2 max-h-[340px] overflow-y-auto">
            {bySub.length === 0 ? <p className="text-sm text-gray-500">No recommendations.</p> :
              bySub.map(r => {
                const maxV = bySub[0].annual_savings || 1
                const pct = (r.annual_savings / maxV) * 100
                return (
                  <button
                    key={r.category + r.subcategory}
                    onClick={() => setSelected(r.category)}
                    className="w-full text-left group"
                  >
                    <div className="flex justify-between text-xs mb-1">
                      <span className="text-gray-300">
                        <span className="text-gray-500 mr-2">{CATEGORY_LABELS[r.category]}</span>
                        {r.subcategory}
                      </span>
                      <span className="text-gray-400">{fmt(r.annual_savings)} · {r.count} rec{r.count !== 1 ? 's' : ''}</span>
                    </div>
                    <div className="h-2 rounded bg-surface-hover overflow-hidden">
                      <div className="h-full transition-all group-hover:brightness-125"
                           style={{ width: `${pct}%`, backgroundColor: CATEGORY_COLORS[r.category] || '#6b7280' }} />
                    </div>
                  </button>
                )
              })
            }
          </div>
        </div>
      </div>

      {/* Recommendations detail list (when a category is selected) */}
      {selected && (
        <div className="bg-surface-card border border-surface-border rounded-xl overflow-hidden">
          <h3 className="text-sm font-semibold text-white p-4 border-b border-surface-border">
            Open recommendations — {CATEGORY_LABELS[selected]}
          </h3>
          {!recs ? <LoadingSpinner message="Loading…" /> :
            recs.length === 0 ? <p className="text-gray-500 text-sm p-6 text-center">No open recommendations.</p> :
            <div className="divide-y divide-surface-border">
              {recs.map(r => (
                <div key={r.rec_id} className="p-4 flex items-start justify-between gap-4">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 mb-1">
                      <SeverityBadge value={r.severity} />
                      <span className="text-xs text-gray-500">{r.agent_source} · {r.subcategory || r.category}</span>
                    </div>
                    <p className="text-sm text-white">{r.title}</p>
                  </div>
                  <div className="text-right shrink-0">
                    <p className="text-success font-semibold">{fmt(r.potential_savings)}</p>
                    <p className="text-xs text-gray-500">annual</p>
                  </div>
                </div>
              ))}
            </div>
          }
        </div>
      )}
    </div>
  )
}
