import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend } from 'recharts'
import { HardDrive, Archive, Snowflake, Trash2, Database } from 'lucide-react'
import { servicesApi } from '../../services/api'
import MetricCard from '../../components/common/MetricCard'
import LoadingSpinner from '../../components/common/LoadingSpinner'

const fmt = (n) => n == null ? '—' : n >= 1_000_000 ? `$${(n / 1_000_000).toFixed(1)}M` : n >= 1_000 ? `$${(n / 1_000).toFixed(1)}K` : `$${(+n).toFixed(0)}`

const CLASS_COLORS = {
  STANDARD: '#ef4444',
  NEARLINE: '#f59e0b',
  COLDLINE: '#3b82f6',
  ARCHIVE:  '#10b981',
}

// ── Recommended-action cell ─────────────────────────────────────────────────
// Storage savings are non-obvious — a row that reads "$240 / yr savings" is
// useless without "WHY". This cell pulls from the `top_rec*` fields the
// backend already attaches via _rec_summary on every resource: title becomes
// the headline, description renders in a hover tooltip with the CLI steps.
function ActionCell({ row }) {
  const action = row.top_rec
  if (!action) {
    return <span className="text-xs text-gray-600">No action — already optimal</span>
  }
  const steps = row.top_rec_steps || []
  const desc  = row.top_rec_description
  return (
    <div className="relative group/act inline-flex max-w-[20rem]">
      <span className="text-xs text-amber-300 truncate cursor-help border-b border-dashed border-amber-700/50">
        {action}
      </span>
      <div className="invisible group-hover/act:visible opacity-0 group-hover/act:opacity-100 transition-opacity
                      absolute right-0 top-6 z-30 w-96
                      bg-surface border border-surface-border rounded-lg shadow-2xl p-3 text-left">
        <p className="text-xs font-semibold text-white mb-1">{action}</p>
        {desc && (
          <p className="text-xs text-gray-400 leading-snug mb-2 whitespace-pre-line">
            {desc.replace(/\*\*/g, '')}
          </p>
        )}
        {steps.length > 0 && (
          <>
            <p className="text-[11px] uppercase tracking-wide text-gray-500 mb-1">Steps</p>
            <ol className="space-y-1 list-decimal list-inside">
              {steps.map((s, i) => (
                <li key={i} className="text-xs text-gray-300 font-mono break-words">{s.replace(/`/g, '')}</li>
              ))}
            </ol>
          </>
        )}
      </div>
    </div>
  )
}

export default function StorageManagement() {
  const { data, isLoading } = useQuery({
    queryKey: ['devops-services'],
    queryFn: () => servicesApi.all().then(r => r.data),
  })

  if (isLoading) return <LoadingSpinner message="Loading storage data…" />

  const d = data || {}
  const buckets = d.storage?.buckets || []
  const orphans = d.storage?.orphan_disks || []
  const snaps = d.storage?.snapshot_policies || []

  const storageSavings = (d.savings_by_category || []).find(c => c.category === 'storage_management')?.annual_savings || 0
  const orphanMonthly = orphans.reduce((s, o) => s + (o.monthlyCost || 0), 0)
  const totalStorageMonthly = d.storage?.total_monthly_cost || 0

  // Bucket current vs optimised
  const topByCost = [...buckets].sort((a,b) => (b.monthlyCost||0) - (a.monthlyCost||0)).slice(0, 10)
  const chartData = topByCost.map(b => ({
    name: b.name.length > 24 ? b.name.slice(0, 22) + '…' : b.name,
    current: b.monthlyCost || 0,
    optimised: Math.max(0, (b.monthlyCost || 0) - (b.total_savings || 0) / 12),
  }))

  const classBreakdown = buckets.reduce((acc, b) => {
    const c = b.storageClass || 'STANDARD'
    acc[c] = (acc[c] || 0) + (b.monthlyCost || 0)
    return acc
  }, {})
  const classRows = Object.entries(classBreakdown).map(([k, v]) => ({ name: k, monthly: v }))
  const classTotal = classRows.reduce((s, r) => s + r.monthly, 0) || 1

  return (
    <div className="p-6 space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Storage Management</h1>
        <p className="text-gray-400 text-sm">Bucket tiers · lifecycle rules · orphan disks · snapshot retention</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard title="Storage Spend"        value={fmt(totalStorageMonthly)} sub="per month" icon={HardDrive} color="info" />
        <MetricCard title="Identified Savings"   value={fmt(storageSavings)} sub="annualised" icon={Archive} color="success" />
        <MetricCard title="Orphan Disks"         value={orphans.length} sub={fmt(orphanMonthly * 12) + " / yr"} icon={Trash2} color="danger" />
        <MetricCard title="Snapshot Policies"    value={snaps.length} sub={fmt(snaps.reduce((s, p) => s + (p.monthlyCost||0), 0)) + " / mo"} icon={Snowflake} color="warning" />
      </div>

      {/* Spend by storage class */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-surface-card border border-surface-border rounded-xl p-4">
          <h3 className="text-sm font-semibold text-white mb-3">Spend by Storage Class</h3>
          <div className="space-y-2">
            {classRows.sort((a,b) => b.monthly - a.monthly).map(r => {
              const pct = r.monthly / classTotal * 100
              return (
                <div key={r.name}>
                  <div className="flex justify-between text-xs mb-1">
                    <span className="text-gray-300 font-mono">{r.name}</span>
                    <span className="text-gray-400">{fmt(r.monthly)} · {pct.toFixed(0)}%</span>
                  </div>
                  <div className="h-2 rounded bg-surface-hover overflow-hidden">
                    <div className="h-full" style={{ width: `${pct}%`, backgroundColor: CLASS_COLORS[r.name] || '#6b7280' }} />
                  </div>
                </div>
              )
            })}
          </div>
        </div>

        <div className="bg-surface-card border border-surface-border rounded-xl p-4">
          <h3 className="text-sm font-semibold text-white mb-3">Current vs Optimised Monthly Cost (top 10 buckets)</h3>
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={chartData} layout="vertical" margin={{ left: 60 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#2a3142" />
              <XAxis type="number" tick={{ fill: '#9ca3af', fontSize: 11 }} />
              <YAxis type="category" dataKey="name" width={150} tick={{ fill: '#9ca3af', fontSize: 10 }} />
              <Tooltip contentStyle={{ backgroundColor: '#1a1f2e', border: '1px solid #2a3142' }} />
              <Legend />
              <Bar dataKey="current" fill="#ef4444" name="Current" />
              <Bar dataKey="optimised" fill="#10b981" name="Optimised" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Buckets table */}
      <div className="bg-surface-card border border-surface-border rounded-xl overflow-visible">
        <h3 className="text-sm font-semibold text-white p-4 border-b border-surface-border">Buckets (top by cost)</h3>
        <div className="overflow-x-auto overflow-y-visible">
          <table className="w-full text-sm">
            <thead className="bg-surface-hover text-xs text-gray-500 uppercase">
              <tr>
                <th className="px-4 py-2 text-left">Bucket</th>
                <th className="px-4 py-2 text-left">Class</th>
                <th className="px-4 py-2 text-right">Size</th>
                <th className="px-4 py-2 text-right">Last Access</th>
                <th className="px-4 py-2 text-left">Lifecycle</th>
                <th className="px-4 py-2 text-right">$/mo</th>
                <th className="px-4 py-2 text-right">Savings</th>
                <th className="px-4 py-2 text-left">Recommended Action</th>
              </tr>
            </thead>
            <tbody>
              {buckets.map(b => (
                <tr key={b.resource_id} className="border-t border-surface-border hover:bg-surface-hover">
                  <td className="px-4 py-2 font-mono text-white">{b.name}</td>
                  <td className="px-4 py-2">
                    <span className="text-xs px-2 py-0.5 rounded font-medium"
                      style={{ backgroundColor: (CLASS_COLORS[b.storageClass] || '#6b7280') + '30',
                               color: CLASS_COLORS[b.storageClass] || '#6b7280' }}>
                      {b.storageClass}
                    </span>
                  </td>
                  <td className="px-4 py-2 text-right text-gray-300">{b.sizeGb} GB</td>
                  <td className="px-4 py-2 text-right text-gray-400">{b.lastAccessDays}d ago</td>
                  <td className="px-4 py-2">
                    {b.lifecycleRulesConfigured
                      ? <span className="text-xs text-green-400">configured</span>
                      : <span className="text-xs text-amber-400">missing</span>}
                  </td>
                  <td className="px-4 py-2 text-right text-gray-300">{fmt(b.monthlyCost)}</td>
                  <td className="px-4 py-2 text-right text-success font-semibold">{b.total_savings ? fmt(b.total_savings) : '—'}</td>
                  <td className="px-4 py-2"><ActionCell row={b} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Orphan disks */}
      <div className="bg-surface-card border border-surface-border rounded-xl overflow-visible">
        <h3 className="text-sm font-semibold text-white p-4 border-b border-surface-border flex items-center gap-2">
          <Trash2 className="w-4 h-4 text-red-400" /> Orphan persistent disks
        </h3>
        {orphans.length === 0 ? (
          <p className="text-sm text-gray-500 p-6 text-center">No orphan disks detected.</p>
        ) : (
          <div className="overflow-x-auto overflow-y-visible">
            <table className="w-full text-sm">
              <thead className="bg-surface-hover text-xs text-gray-500 uppercase">
                <tr>
                  <th className="px-4 py-2 text-left">Disk</th>
                  <th className="px-4 py-2 text-left">Region</th>
                  <th className="px-4 py-2 text-right">Size</th>
                  <th className="px-4 py-2 text-left">Type</th>
                  <th className="px-4 py-2 text-right">Detached</th>
                  <th className="px-4 py-2 text-right">$/mo</th>
                  <th className="px-4 py-2 text-left">Recommended Action</th>
                </tr>
              </thead>
              <tbody>
                {orphans.map(o => (
                  <tr key={o.resource_id} className="border-t border-surface-border hover:bg-surface-hover">
                    <td className="px-4 py-2 font-mono text-white">{o.name}</td>
                    <td className="px-4 py-2 text-gray-400">{o.region}</td>
                    <td className="px-4 py-2 text-right text-gray-300">{o.sizeGb} GB</td>
                    <td className="px-4 py-2 text-gray-400">{o.diskType}</td>
                    <td className="px-4 py-2 text-right text-amber-400">{o.detachedDays}d</td>
                    <td className="px-4 py-2 text-right text-red-400 font-semibold">{fmt(o.monthlyCost)}</td>
                    <td className="px-4 py-2"><ActionCell row={o} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Snapshot policies */}
      <div className="bg-surface-card border border-surface-border rounded-xl overflow-visible">
        <h3 className="text-sm font-semibold text-white p-4 border-b border-surface-border flex items-center gap-2">
          <Snowflake className="w-4 h-4 text-blue-400" /> Snapshot policies
        </h3>
        <div className="overflow-x-auto overflow-y-visible">
          <table className="w-full text-sm">
            <thead className="bg-surface-hover text-xs text-gray-500 uppercase">
              <tr>
                <th className="px-4 py-2 text-left">Policy</th>
                <th className="px-4 py-2 text-left">Region</th>
                <th className="px-4 py-2 text-right">Retention</th>
                <th className="px-4 py-2 text-right">Snapshots</th>
                <th className="px-4 py-2 text-right">$/mo</th>
                <th className="px-4 py-2 text-left">Recommended Action</th>
              </tr>
            </thead>
            <tbody>
              {snaps.map(p => (
                <tr key={p.resource_id} className="border-t border-surface-border hover:bg-surface-hover">
                  <td className="px-4 py-2 font-mono text-white">{p.name}</td>
                  <td className="px-4 py-2 text-gray-400">{p.region}</td>
                  <td className="px-4 py-2 text-right text-gray-300">{p.retentionDays}d</td>
                  <td className="px-4 py-2 text-right text-gray-300">—</td>
                  <td className="px-4 py-2 text-right text-gray-300">{fmt(p.monthlyCost)}</td>
                  <td className="px-4 py-2"><ActionCell row={p} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
