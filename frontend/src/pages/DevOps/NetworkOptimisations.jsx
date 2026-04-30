import { useQuery } from '@tanstack/react-query'
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, PieChart, Pie, Cell, Legend } from 'recharts'
import { Network, Globe, Activity, Router, RefreshCcw } from 'lucide-react'
import { servicesApi } from '../../services/api'
import MetricCard from '../../components/common/MetricCard'
import LoadingSpinner from '../../components/common/LoadingSpinner'

const fmt = (n) => n == null ? '—' : n >= 1_000_000 ? `$${(n / 1_000_000).toFixed(1)}M` : n >= 1_000 ? `$${(n / 1_000).toFixed(1)}K` : `$${(+n).toFixed(0)}`

const EGRESS_COLORS = {
  internet_same_continent:          '#3b82f6',
  internet_cross_continent:         '#ef4444',
  intra_region:                     '#6b7280',
  inter_region_same_continent:      '#f59e0b',
  inter_region_cross_continent:     '#b91c1c',
  interconnect:                     '#10b981',
  cdn_edge:                         '#8b5cf6',
}

export default function NetworkOptimisations() {
  const { data, isLoading } = useQuery({
    queryKey: ['devops-services'],
    queryFn: () => servicesApi.all().then(r => r.data),
  })

  if (isLoading) return <LoadingSpinner message="Loading network data…" />

  const d = data || {}
  const net = d.network || {}
  const lbs = net.loadbalancers || []
  const ips = net.addresses || []
  const nats = net.nat_gateways || []
  const cdn = net.cdn_backends || []
  const vpns = net.vpn_tunnels || []
  const egress = net.egress_aggregates || []

  const idleLbs  = lbs.filter(l => l.idle)
  const idleLbCost  = idleLbs.reduce((s, l) => s + (l.monthlyCost || 0), 0)
  const unusedIps = ips.filter(i => !i.inUse)
  const unusedIpCost = unusedIps.reduce((s, i) => s + (i.monthlyCost || 0), 0)
  const networkSavings = (d.savings_by_category || []).find(c => c.category === 'network_optimization')?.annual_savings || 0
  const totalNetworkMonthly = net.total_monthly_cost || 0

  // Aggregate egress by destination kind across all source regions
  const egressByKind = {}
  egress.forEach(e => {
    ;(e.rows || []).forEach(row => {
      const k = row.destKind
      if (!egressByKind[k]) egressByKind[k] = { name: row.destKindLabel || k, value: 0, gb: 0 }
      egressByKind[k].value += row.monthlyCost || 0
      egressByKind[k].gb    += row.gb30d || 0
    })
  })
  const egressPie = Object.entries(egressByKind).map(([k, v]) => ({ kind: k, ...v }))
    .filter(x => x.value > 0).sort((a, b) => b.value - a.value)

  // Aggregate by source region
  const egressBySource = egress.map(e => ({
    region: e.region,
    monthly: e.totalMonthlyCost || 0,
  })).sort((a, b) => b.monthly - a.monthly)

  return (
    <div className="p-6 space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Network Optimisations</h1>
        <p className="text-gray-400 text-sm">Egress shape · idle load balancers · unused IPs · NAT & CDN · VPN/Interconnect</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard title="Network Spend"       value={fmt(totalNetworkMonthly)} sub="per month" icon={Network} color="info" />
        <MetricCard title="Identified Savings"  value={fmt(networkSavings)} sub="annualised" icon={Activity} color="success" />
        <MetricCard title="Idle Load Balancers" value={`${idleLbs.length} / ${lbs.length}`} sub={fmt(idleLbCost * 12) + ' / yr'} icon={Globe} color="danger" />
        <MetricCard title="Unused Static IPs"   value={`${unusedIps.length} / ${ips.length}`} sub={fmt(unusedIpCost * 12) + ' / yr'} icon={Router} color="warning" />
      </div>

      {/* Egress breakdown */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-surface-card border border-surface-border rounded-xl p-4">
          <h3 className="text-sm font-semibold text-white mb-3">30-day Egress Cost by Destination Kind</h3>
          <ResponsiveContainer width="100%" height={300}>
            <PieChart>
              <Pie data={egressPie} dataKey="value" nameKey="name" cx="50%" cy="50%" outerRadius={100} label={({ name, percent }) => `${(percent * 100).toFixed(0)}%`}>
                {egressPie.map((entry) => <Cell key={entry.kind} fill={EGRESS_COLORS[entry.kind] || '#6b7280'} />)}
              </Pie>
              <Tooltip formatter={(v) => fmt(v)} contentStyle={{ backgroundColor: '#1a1f2e', border: '1px solid #2a3142' }} />
              <Legend wrapperStyle={{ fontSize: '11px' }} />
            </PieChart>
          </ResponsiveContainer>
        </div>
        <div className="bg-surface-card border border-surface-border rounded-xl p-4">
          <h3 className="text-sm font-semibold text-white mb-3">Egress Cost by Source Region</h3>
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={egressBySource} layout="vertical">
              <CartesianGrid strokeDasharray="3 3" stroke="#2a3142" />
              <XAxis type="number" tick={{ fill: '#9ca3af', fontSize: 11 }} />
              <YAxis type="category" dataKey="region" tick={{ fill: '#9ca3af', fontSize: 11 }} width={90} />
              <Tooltip formatter={(v) => fmt(v)} contentStyle={{ backgroundColor: '#1a1f2e', border: '1px solid #2a3142' }} />
              <Bar dataKey="monthly" fill="#3b82f6" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Idle LBs */}
      <div className="bg-surface-card border border-surface-border rounded-xl overflow-hidden">
        <h3 className="text-sm font-semibold text-white p-4 border-b border-surface-border flex items-center gap-2">
          <Globe className="w-4 h-4 text-red-400" /> Idle load balancers
        </h3>
        {idleLbs.length === 0 ? (
          <p className="text-sm text-gray-500 p-6 text-center">No idle load balancers detected.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-surface-hover text-xs text-gray-500 uppercase">
                <tr>
                  <th className="px-4 py-2 text-left">Name</th>
                  <th className="px-4 py-2 text-left">Type</th>
                  <th className="px-4 py-2 text-left">Region</th>
                  <th className="px-4 py-2 text-right">30d traffic</th>
                  <th className="px-4 py-2 text-right">$/mo</th>
                </tr>
              </thead>
              <tbody>
                {idleLbs.map(l => (
                  <tr key={l.resource_id} className="border-t border-surface-border hover:bg-surface-hover">
                    <td className="px-4 py-2 font-mono text-white">{l.name}</td>
                    <td className="px-4 py-2 text-gray-400">—</td>
                    <td className="px-4 py-2 text-gray-400">{l.region}</td>
                    <td className="px-4 py-2 text-right text-gray-400">{(l.totalGb30d || 0).toFixed(1)} GB</td>
                    <td className="px-4 py-2 text-right text-red-400 font-semibold">{fmt(l.monthlyCost)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Unused IPs */}
      <div className="bg-surface-card border border-surface-border rounded-xl overflow-hidden">
        <h3 className="text-sm font-semibold text-white p-4 border-b border-surface-border flex items-center gap-2">
          <Router className="w-4 h-4 text-amber-400" /> Unused static IPs
        </h3>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-surface-hover text-xs text-gray-500 uppercase">
              <tr>
                <th className="px-4 py-2 text-left">Name</th>
                <th className="px-4 py-2 text-left">Region</th>
                <th className="px-4 py-2 text-right">Reserved</th>
                <th className="px-4 py-2 text-right">$/mo</th>
              </tr>
            </thead>
            <tbody>
              {unusedIps.map(i => (
                <tr key={i.resource_id} className="border-t border-surface-border hover:bg-surface-hover">
                  <td className="px-4 py-2 font-mono text-white">{i.name}</td>
                  <td className="px-4 py-2 text-gray-400">{i.region}</td>
                  <td className="px-4 py-2 text-right text-gray-400">{i.reservedSinceDays || 0}d</td>
                  <td className="px-4 py-2 text-right text-amber-400 font-semibold">{fmt(i.monthlyCost)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* NAT + CDN + VPN rows */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="bg-surface-card border border-surface-border rounded-xl p-4">
          <h3 className="text-sm font-semibold text-white mb-3">NAT gateways</h3>
          <div className="space-y-2">
            {nats.map(n => (
              <div key={n.resource_id} className="border border-surface-border rounded p-2 text-sm">
                <div className="flex justify-between"><span className="font-mono text-white">{n.name}</span><span className="text-gray-300">{fmt(n.monthlyCost)}</span></div>
                <div className="text-xs text-gray-500">peak {Math.round(n.peakUtilizationPct || 0)}% · avg {Math.round(n.avgUtilizationPct || 0)}% · {n.natIpAllocatePort} ports</div>
              </div>
            ))}
          </div>
        </div>
        <div className="bg-surface-card border border-surface-border rounded-xl p-4">
          <h3 className="text-sm font-semibold text-white mb-3">CDN backends</h3>
          <div className="space-y-2">
            {cdn.map(c => (
              <div key={c.resource_id} className="border border-surface-border rounded p-2 text-sm">
                <div className="flex justify-between">
                  <span className="font-mono text-white">{c.name}</span>
                  <span className={c.enabled ? 'text-green-400 text-xs' : 'text-red-400 text-xs'}>{c.enabled ? 'ENABLED' : 'DISABLED'}</span>
                </div>
                <div className="text-xs text-gray-500">hit ratio {Math.round(c.cacheHitRatio || 0)}% · {fmt(c.monthlyCost)}/mo</div>
              </div>
            ))}
          </div>
        </div>
        <div className="bg-surface-card border border-surface-border rounded-xl p-4">
          <h3 className="text-sm font-semibold text-white mb-3 flex items-center gap-2">
            <RefreshCcw className="w-4 h-4 text-green-400" /> VPN tunnels
          </h3>
          <div className="space-y-2">
            {vpns.map(v => (
              <div key={v.resource_id} className="border border-surface-border rounded p-2 text-sm">
                <div className="flex justify-between"><span className="font-mono text-white">{v.name}</span><span className="text-gray-300">{fmt(v.monthlyCost)}</span></div>
                <div className="text-xs text-gray-500">{(v.throughputGb30d || 0).toFixed(0)} GB/30d · {v.region}</div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
