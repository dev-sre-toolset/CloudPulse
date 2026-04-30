import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Database, Server, HardDrive, Cpu, Zap, Layers } from 'lucide-react'
import { servicesApi, recsApi } from '../../services/api'
import MetricCard from '../../components/common/MetricCard'
import SeverityBadge from '../../components/common/SeverityBadge'
import LoadingSpinner from '../../components/common/LoadingSpinner'

const fmt = (n) =>
  n == null ? '—' :
  n >= 1_000_000 ? `$${(n / 1_000_000).toFixed(1)}M` :
  n >= 1_000     ? `$${(n / 1_000).toFixed(1)}K` :
                   `$${(+n).toFixed(0)}`

function UtilBar({ value, warn = 50, good = 80 }) {
  const pct = Math.min(100, Math.max(0, value || 0))
  const color = pct < warn ? 'bg-red-500/70' : pct < good ? 'bg-amber-500/70' : 'bg-green-500/70'
  return (
    <div className="w-24 h-2 rounded bg-surface-hover overflow-hidden">
      <div className={`h-full ${color}`} style={{ width: `${pct}%` }} />
    </div>
  )
}

const TABS = [
  { key: 'sql',       label: 'Cloud SQL',     icon: Database },
  { key: 'bigquery',  label: 'BigQuery',      icon: Layers   },
  { key: 'redis',     label: 'Memorystore',   icon: Zap      },
  { key: 'memcached', label: 'Memcached',     icon: Server   },
  { key: 'clusters',  label: 'GKE Clusters',  icon: Cpu      },
  { key: 'nodepools', label: 'Node Pools',    icon: Layers   },
]

export default function ManagedServices() {
  const { data, isLoading, error } = useQuery({
    queryKey: ['devops-services'],
    queryFn: () => servicesApi.all().then(r => r.data),
  })
  const [tab, setTab] = useState('sql')

  if (isLoading) return <LoadingSpinner message="Loading managed services…" />
  if (error)     return <div className="text-danger p-6">Failed to load services</div>

  const d = data || {}
  const scalingSavings = (d.savings_by_category || []).find(c => c.category === 'managed_scaling')?.annual_savings || 0
  const totalRecs = (d.savings_by_category || []).reduce((s, c) => s + c.count, 0)

  const dbsMonthly     = d.databases?.total_monthly_cost     || 0
  const cachesMonthly  = d.caches?.total_monthly_cost        || 0
  const k8sMonthly     = d.kubernetes?.total_monthly_cost    || 0
  const totalMonthly   = dbsMonthly + cachesMonthly + k8sMonthly

  const rows = {
    sql:       d.databases?.sql       || [],
    bigquery:  d.databases?.bigquery  || [],
    redis:     d.caches?.redis        || [],
    memcached: d.caches?.memcached    || [],
    clusters:  d.kubernetes?.clusters || [],
    nodepools: d.kubernetes?.nodepools|| [],
  }

  return (
    <div className="p-6 space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Managed Services</h1>
        <p className="text-gray-400 text-sm">Cloud SQL · BigQuery · Memorystore · GKE — scaling & rightsizing opportunities</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard title="Managed Services Spend" value={fmt(totalMonthly)} sub="per month (est.)" icon={Database} color="info" />
        <MetricCard title="Identified Scaling Savings" value={fmt(scalingSavings)} sub="annualised" icon={Zap} color="success" />
        <MetricCard title="Databases"                 value={`${rows.sql.length} SQL · ${rows.bigquery.length} BQ`} icon={Database} color="brand" />
        <MetricCard title="Open Recommendations"      value={totalRecs} sub="across all categories" icon={HardDrive} color="warning" />
      </div>

      {/* Tabs */}
      <div className="flex gap-2 flex-wrap border-b border-surface-border pb-2">
        {TABS.map(({ key, label, icon: Icon }) => (
          <button key={key} onClick={() => setTab(key)}
            className={`flex items-center gap-2 px-3 py-1.5 rounded text-sm font-medium transition-colors
              ${tab === key ? 'bg-brand/20 text-brand-light' : 'text-gray-400 hover:bg-surface-hover'}`}>
            <Icon className="w-4 h-4" />
            {label}
            <span className="text-xs text-gray-500">({rows[key].length})</span>
          </button>
        ))}
      </div>

      {/* Table */}
      <div className="bg-surface-card border border-surface-border rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <ResourceTable tab={tab} rows={rows[tab]} />
        </div>
      </div>

      {/* Per-category rollup */}
      <div className="bg-surface-card border border-surface-border rounded-xl p-4">
        <h3 className="text-sm font-semibold text-white mb-3">Recommendations by Sub-category</h3>
        <SubcategoryList rows={d.savings_by_subcategory || []} filterCategory="managed_scaling" />
      </div>
    </div>
  )
}

function ResourceTable({ tab, rows }) {
  if (!rows.length) {
    return <div className="text-center text-gray-500 py-10">No resources of this type ingested yet.</div>
  }

  if (tab === 'sql') return <SqlTable rows={rows} />
  if (tab === 'bigquery') return <BqTable rows={rows} />
  if (tab === 'redis') return <RedisTable rows={rows} />
  if (tab === 'memcached') return <MemcachedTable rows={rows} />
  if (tab === 'clusters') return <ClusterTable rows={rows} />
  if (tab === 'nodepools') return <NodepoolTable rows={rows} />
  return null
}

function SqlTable({ rows }) {
  return (
    <table className="w-full text-sm">
      <thead className="bg-surface-hover text-xs text-gray-500 uppercase">
        <tr>
          <th className="px-4 py-2 text-left">Instance</th>
          <th className="px-4 py-2 text-left">Tier</th>
          <th className="px-4 py-2 text-left">Region · HA</th>
          <th className="px-4 py-2 text-left">CPU / Mem</th>
          <th className="px-4 py-2 text-left">PITR</th>
          <th className="px-4 py-2 text-right">$/mo</th>
          <th className="px-4 py-2 text-right">Savings</th>
          <th className="px-4 py-2 text-left">Flag</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(r => {
          const monthly = (r.hourlyCost || 0) * 730 + (r.monthlyCost || 0)
          return (
            <tr key={r.resource_id} className="border-t border-surface-border hover:bg-surface-hover">
              <td className="px-4 py-2 font-mono text-white">{r.name}</td>
              <td className="px-4 py-2 text-gray-300">{r.tier}</td>
              <td className="px-4 py-2 text-gray-400">{r.region} · {r.availabilityType}</td>
              <td className="px-4 py-2 flex items-center gap-2">
                <UtilBar value={r.currentCpuUtilization} />
                <span className="text-xs text-gray-400">{Math.round(r.currentCpuUtilization || 0)}% / {Math.round(r.currentMemoryUtilization || 0)}%</span>
              </td>
              <td className="px-4 py-2 text-xs">
                {r.pointInTimeRecoveryEnabled
                  ? <span className="text-green-400">enabled</span>
                  : <span className="text-gray-500">off</span>}
              </td>
              <td className="px-4 py-2 text-right text-gray-300">{fmt(monthly)}</td>
              <td className="px-4 py-2 text-right text-success font-semibold">{r.total_savings ? fmt(r.total_savings) : '—'}</td>
              <td className="px-4 py-2">
                {r.publicIpEnabled && <span className="text-xs px-2 py-0.5 rounded bg-red-900/30 text-red-400 border border-red-800">PUBLIC IP</span>}
              </td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

function BqTable({ rows }) {
  return (
    <table className="w-full text-sm">
      <thead className="bg-surface-hover text-xs text-gray-500 uppercase">
        <tr>
          <th className="px-4 py-2 text-left">Dataset</th>
          <th className="px-4 py-2 text-left">Pricing</th>
          <th className="px-4 py-2 text-right">Slots</th>
          <th className="px-4 py-2 text-left">Slot Util</th>
          <th className="px-4 py-2 text-right">Bytes Scanned 30d</th>
          <th className="px-4 py-2 text-right">$/mo</th>
          <th className="px-4 py-2 text-right">Savings</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(r => (
          <tr key={r.resource_id} className="border-t border-surface-border hover:bg-surface-hover">
            <td className="px-4 py-2 font-mono text-white">{r.name}</td>
            <td className="px-4 py-2"><span className={`text-xs px-2 py-0.5 rounded ${r.pricingModel === 'flat-rate' ? 'bg-blue-900/30 text-blue-400' : 'bg-amber-900/30 text-amber-400'}`}>{r.pricingModel}</span></td>
            <td className="px-4 py-2 text-right text-gray-300">{r.slotCommitment || '—'}</td>
            <td className="px-4 py-2">
              {r.slotCommitment ? (<div className="flex items-center gap-2"><UtilBar value={r.avgSlotUtilization} /><span className="text-xs text-gray-400">{Math.round(r.avgSlotUtilization || 0)}%</span></div>) : <span className="text-gray-500">—</span>}
            </td>
            <td className="px-4 py-2 text-right text-gray-300">{(r.bytesScanned30dTb || 0).toFixed(1)} TB</td>
            <td className="px-4 py-2 text-right text-gray-300">{fmt(r.monthlyCost)}</td>
            <td className="px-4 py-2 text-right text-success font-semibold">{r.total_savings ? fmt(r.total_savings) : '—'}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function RedisTable({ rows }) {
  return (
    <table className="w-full text-sm">
      <thead className="bg-surface-hover text-xs text-gray-500 uppercase">
        <tr>
          <th className="px-4 py-2 text-left">Instance</th>
          <th className="px-4 py-2 text-left">Tier</th>
          <th className="px-4 py-2 text-right">Size</th>
          <th className="px-4 py-2 text-left">Usage</th>
          <th className="px-4 py-2 text-right">$/mo</th>
          <th className="px-4 py-2 text-right">Savings</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(r => (
          <tr key={r.resource_id} className="border-t border-surface-border hover:bg-surface-hover">
            <td className="px-4 py-2 font-mono text-white">{r.name}</td>
            <td className="px-4 py-2 text-gray-300">{r.tier}</td>
            <td className="px-4 py-2 text-right text-gray-300">{r.memorySizeGb} GB</td>
            <td className="px-4 py-2 flex items-center gap-2">
              <UtilBar value={r.currentUsagePct} />
              <span className="text-xs text-gray-400">{Math.round(r.currentUsagePct || 0)}%</span>
            </td>
            <td className="px-4 py-2 text-right text-gray-300">{fmt(r.monthlyCost)}</td>
            <td className="px-4 py-2 text-right text-success font-semibold">{r.total_savings ? fmt(r.total_savings) : '—'}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function MemcachedTable({ rows }) {
  return (
    <table className="w-full text-sm">
      <thead className="bg-surface-hover text-xs text-gray-500 uppercase">
        <tr>
          <th className="px-4 py-2 text-left">Instance</th>
          <th className="px-4 py-2 text-left">Region</th>
          <th className="px-4 py-2 text-left">Usage</th>
          <th className="px-4 py-2 text-right">$/mo</th>
          <th className="px-4 py-2 text-right">Savings</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(r => (
          <tr key={r.resource_id} className="border-t border-surface-border hover:bg-surface-hover">
            <td className="px-4 py-2 font-mono text-white">{r.name}</td>
            <td className="px-4 py-2 text-gray-400">{r.region}</td>
            <td className="px-4 py-2 flex items-center gap-2">
              <UtilBar value={r.currentUsagePct} />
              <span className="text-xs text-gray-400">{Math.round(r.currentUsagePct || 0)}%</span>
            </td>
            <td className="px-4 py-2 text-right text-gray-300">{fmt(r.monthlyCost)}</td>
            <td className="px-4 py-2 text-right text-success font-semibold">{r.total_savings ? fmt(r.total_savings) : '—'}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function ClusterTable({ rows }) {
  return (
    <table className="w-full text-sm">
      <thead className="bg-surface-hover text-xs text-gray-500 uppercase">
        <tr>
          <th className="px-4 py-2 text-left">Cluster</th>
          <th className="px-4 py-2 text-left">Region</th>
          <th className="px-4 py-2 text-left">K8s</th>
          <th className="px-4 py-2 text-right">Nodes</th>
          <th className="px-4 py-2 text-left">EOL</th>
          <th className="px-4 py-2 text-right">Savings</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(r => (
          <tr key={r.resource_id} className="border-t border-surface-border hover:bg-surface-hover">
            <td className="px-4 py-2 font-mono text-white">{r.name}</td>
            <td className="px-4 py-2 text-gray-400">{r.region}</td>
            <td className="px-4 py-2 text-gray-300">—</td>
            <td className="px-4 py-2 text-right text-gray-300">{r.nodeCount}</td>
            <td className="px-4 py-2 text-gray-400">—</td>
            <td className="px-4 py-2 text-right text-success font-semibold">{r.total_savings ? fmt(r.total_savings) : '—'}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function NodepoolTable({ rows }) {
  return (
    <table className="w-full text-sm">
      <thead className="bg-surface-hover text-xs text-gray-500 uppercase">
        <tr>
          <th className="px-4 py-2 text-left">Node Pool</th>
          <th className="px-4 py-2 text-left">Machine</th>
          <th className="px-4 py-2 text-right">Nodes</th>
          <th className="px-4 py-2 text-left">Autoscale</th>
          <th className="px-4 py-2 text-left">CPU / Mem</th>
          <th className="px-4 py-2 text-right">$/mo</th>
          <th className="px-4 py-2 text-right">Savings</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(r => (
          <tr key={r.resource_id} className="border-t border-surface-border hover:bg-surface-hover">
            <td className="px-4 py-2 font-mono text-white">{r.name}</td>
            <td className="px-4 py-2 text-gray-300">—</td>
            <td className="px-4 py-2 text-right text-gray-300">{r.currentNodeCount}</td>
            <td className="px-4 py-2">
              {r.autoscalingEnabled ? <span className="text-xs text-green-400">on</span> : <span className="text-xs text-gray-500">off</span>}
            </td>
            <td className="px-4 py-2 flex items-center gap-2">
              <UtilBar value={r.currentCpuUtilization} />
              <span className="text-xs text-gray-400">{Math.round(r.currentCpuUtilization || 0)}% / {Math.round(r.currentMemoryUtilization || 0)}%</span>
            </td>
            <td className="px-4 py-2 text-right text-gray-300">{fmt(r.monthlyCost)}</td>
            <td className="px-4 py-2 text-right text-success font-semibold">{r.total_savings ? fmt(r.total_savings) : '—'}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function SubcategoryList({ rows, filterCategory }) {
  const filtered = rows.filter(r => !filterCategory || r.category === filterCategory)
  if (!filtered.length) return <p className="text-sm text-gray-500">No open recommendations in this category.</p>
  return (
    <div className="space-y-2">
      {filtered.sort((a, b) => b.annual_savings - a.annual_savings).map(r => (
        <div key={r.category + r.subcategory} className="flex items-center justify-between text-sm bg-surface-hover rounded px-3 py-2">
          <span className="text-gray-300">{r.subcategory}</span>
          <span className="flex items-center gap-4">
            <span className="text-xs text-gray-500">{r.count} rec{r.count !== 1 ? 's' : ''}</span>
            <span className="text-success font-semibold">{fmt(r.annual_savings)}</span>
          </span>
        </div>
      ))}
    </div>
  )
}
