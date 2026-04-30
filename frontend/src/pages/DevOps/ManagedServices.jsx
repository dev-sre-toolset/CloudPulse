import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Database, Server, HardDrive, Cpu, Zap, Layers, Info } from 'lucide-react'
import { servicesApi, recsApi } from '../../services/api'
import MetricCard from '../../components/common/MetricCard'
import SeverityBadge from '../../components/common/SeverityBadge'
import LoadingSpinner from '../../components/common/LoadingSpinner'

const fmt = (n) =>
  n == null ? '—' :
  n >= 1_000_000 ? `$${(n / 1_000_000).toFixed(1)}M` :
  n >= 1_000     ? `$${(n / 1_000).toFixed(1)}K` :
                   `$${(+n).toFixed(0)}`

// ── Subcategory explainers ──────────────────────────────────────────────────
// Each entry tells the user what the subcategory means and HOW the savings
// are realised. Surfaced as a hover tooltip on the "Recommendations by
// Sub-category" rollup so the dollar number is no longer opaque.
const SUBCATEGORY_INFO = {
  bigquery_slots: {
    label: 'BigQuery Slot Reservations',
    summary: 'Switch heavy on-demand BigQuery datasets to flat-rate slot reservations, or shrink existing reservations whose slots sit idle.',
    how_to_save: [
      'Identify datasets spending >$2k/mo on on-demand queries',
      'Size a flat-rate reservation via BigQuery slot estimator',
      'For existing reservations under 35% utilisation, halve the slot commitment',
    ],
  },
  autoscale: {
    label: 'GKE Autoscaler',
    summary: 'Enable the cluster autoscaler on node pools that run a fixed number of nodes so they shrink during off-peak traffic.',
    how_to_save: [
      'Enable cluster autoscaling: `--enable-autoscaling --min-nodes=1 --max-nodes=N`',
      'Typical 20% off-peak savings on always-on pools',
    ],
  },
  cache_scaling: {
    label: 'Memorystore Right-sizing',
    summary: 'Shrink Redis/Memcached instances that are oversized for their actual memory usage, or downgrade non-HA workloads to Basic tier.',
    how_to_save: [
      'For instances <40% memory used: shrink to ~50% of current size',
      'For non-prod / matchmaking caches on STANDARD_HA: drop to Basic tier (~60% off)',
      'Retire Memcached clusters with <15% utilisation',
    ],
  },
  gke_pool: {
    label: 'GKE Node Pool Right-sizing',
    summary: 'Reduce node count or migrate to GKE Autopilot on pools where CPU/memory utilisation stays well below 50%.',
    how_to_save: [
      'For pools <25% CPU + <45% mem: resize to ~40-50% of current node count',
      'For small non-prod clusters: evaluate GKE Autopilot (pay per pod, not per node)',
    ],
  },
  sql_scaling: {
    label: 'Cloud SQL Tier Reduction',
    summary: 'Drop Cloud SQL instances one tier when CPU/memory/connections are consistently low, and disable PITR on non-prod.',
    how_to_save: [
      'For instances <20% CPU, <40% mem, <25% connections: drop one tier (~45% off)',
      'Disable Point-in-Time Recovery on non-prod instances (saves ~15% of storage cost)',
    ],
  },
  gke_control_plane: {
    label: 'GKE Control Plane Tier',
    summary: 'Move non-prod GKE clusters from a regional control plane to zonal — Google charges ~$73/mo per regional control plane and zonal is free for the first cluster.',
    how_to_save: [
      'Recreate non-prod clusters with `--zone` instead of `--region`',
      'Or migrate workloads onto an existing zonal cluster',
    ],
  },
  upgrade: {
    label: 'GKE Version Upgrade',
    summary: 'Upgrade GKE clusters approaching or past Kubernetes EOL — Google starts charging an extended-support premium per cluster after EOL.',
    how_to_save: [
      'Upgrade master, then node pools one at a time',
      'Avoids the per-cluster EOL surcharge and CVE exposure',
    ],
  },
  // Storage / network / compute subcategories appear elsewhere but are listed
  // here for completeness so the tooltip never falls back to "no info".
  bucket_tier:        { label: 'Storage Bucket Tier',       summary: 'Move cold buckets to Nearline / Coldline / Archive based on last-access age.', how_to_save: ['Set lifecycle rule: → Nearline at 30d, → Coldline at 90d, → Archive at 365d'] },
  lifecycle:          { label: 'Storage Lifecycle Rules',   summary: 'Add lifecycle rules to auto-prune old objects and partitions.', how_to_save: ['Set object TTL', 'Set BigQuery partition expiration'] },
  orphan_disk:        { label: 'Orphan Persistent Disks',   summary: 'Detached PDs left behind after VM deletion still cost money.', how_to_save: ['Delete PDs detached for >30 days after snapshotting if needed'] },
  snapshot_retention: { label: 'Snapshot / Backup Retention', summary: 'Long backup chains compound storage cost on non-prod systems.', how_to_save: ['Reduce non-prod retention to 7 days'] },
  object_versioning:  { label: 'Object Versioning',         summary: 'Versioned objects in non-prod buckets accumulate cost silently.', how_to_save: ['Disable versioning or set noncurrent-version expiration'] },
  shutdown:           { label: 'Instance Shutdown',          summary: 'Idle / terminated VMs left running.', how_to_save: ['Stop or delete instances under 10% CPU + 20% memory'] },
  resize:             { label: 'Instance Right-sizing',      summary: 'Drop machine type one notch when CPU/mem stays low.', how_to_save: ['n1-standard-16 → n1-standard-8 etc.'] },
  spot:               { label: 'Spot / Preemptible',         summary: 'Move stateless game servers to Spot pricing.', how_to_save: ['Recreate as preemptible — saves ~65%'] },
  iops:               { label: 'Disk Tier Downgrade',        summary: 'pd-ssd / pd-extreme on workloads that don\'t need the IOPS.', how_to_save: ['Migrate to pd-balanced or pd-standard'] },
  gpu:                { label: 'GPU Right-sizing',           summary: 'GPUs attached to VMs that barely use them.', how_to_save: ['Detach GPU or move workload to a CPU-only fleet'] },
  compute_cud:        { label: 'Compute Committed Use',      summary: 'Steady-state compute spend without a CUD.', how_to_save: ['Buy a 1y or 3y CUD on the baseline'] },
  sql_commit:         { label: 'Cloud SQL CUD',              summary: 'Steady SQL spend without committed use discount.', how_to_save: ['Buy a 1y SQL CUD on the production tier'] },
  non_prod_pause:     { label: 'Non-prod Pause',             summary: 'Non-prod environments running 24/7.', how_to_save: ['Schedule shutdown nights & weekends'] },
  off_hours_shutdown: { label: 'Off-hours Shutdown',         summary: 'Dev/staging VMs running outside working hours.', how_to_save: ['Schedule stop at 19:00, start at 08:00 weekdays'] },
  idle_lb:            { label: 'Idle Load Balancers',        summary: 'Load balancers with zero healthy backends.', how_to_save: ['Delete the LB and its forwarding rules'] },
  unused_ip:          { label: 'Unused Static IPs',          summary: 'Reserved static IPs not bound to a resource.', how_to_save: ['Release the static IP'] },
  egress_consolidation: { label: 'Egress Consolidation',     summary: 'Cross-region egress that could be served from a closer region.', how_to_save: ['Co-locate clients/services in the same region'] },
  cdn_gap:            { label: 'CDN Coverage Gap',           summary: 'High-egress backends not behind Cloud CDN.', how_to_save: ['Enable Cloud CDN on the backend'] },
  nat_rightsize:      { label: 'NAT Gateway Right-sizing',   summary: 'NAT gateway with over-allocated ports.', how_to_save: ['Reduce min-ports-per-VM allocation'] },
  vpn_interconnect:   { label: 'VPN → Interconnect',         summary: 'High-throughput VPN tunnels priced higher than dedicated interconnect.', how_to_save: ['Migrate to Partner / Dedicated Interconnect'] },
  public_access:      { label: 'Public Access',              summary: 'Resource exposed publicly — security, not cost.', how_to_save: ['Switch to private IP / VPC peering'] },
}

function SubcategoryInfo({ subcategory }) {
  const info = SUBCATEGORY_INFO[subcategory]
  if (!info) return null
  return (
    <div className="relative group/info inline-flex">
      <Info className="w-3.5 h-3.5 text-gray-500 hover:text-brand-light cursor-help" />
      <div className="invisible group-hover/info:visible opacity-0 group-hover/info:opacity-100 transition-opacity
                      absolute left-5 top-1/2 -translate-y-1/2 z-30 w-80
                      bg-surface border border-surface-border rounded-lg shadow-2xl p-3 text-left">
        <p className="text-xs font-semibold text-white mb-1">{info.label}</p>
        <p className="text-xs text-gray-400 leading-snug mb-2">{info.summary}</p>
        <p className="text-[11px] uppercase tracking-wide text-gray-500 mb-1">How to save</p>
        <ul className="space-y-0.5">
          {info.how_to_save.map((s, i) => (
            <li key={i} className="text-xs text-gray-300 flex gap-1.5">
              <span className="text-brand-light">›</span>
              <span>{s}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}

// ── Inline "Action" cell ────────────────────────────────────────────────────
// Used in every per-resource table to make the Savings column actionable:
// the cell shows the top recommendation title; hovering reveals the full
// description and CLI steps that produce the saving.
function ActionCell({ row }) {
  const action = row.top_rec
  if (!action) {
    return <span className="text-xs text-gray-600">No action — already optimal</span>
  }
  const steps = row.top_rec_steps || []
  const desc  = row.top_rec_description
  return (
    <div className="relative group/act inline-flex max-w-[22rem]">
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
      <div className="bg-surface-card border border-surface-border rounded-xl overflow-visible">
        <div className="overflow-x-auto overflow-y-visible">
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
          <th className="px-4 py-2 text-left">PITR</th>
          <th className="px-4 py-2 text-right">$/mo</th>
          <th className="px-4 py-2 text-right">Savings</th>
          <th className="px-4 py-2 text-left">Recommended Action</th>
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
              <td className="px-4 py-2 text-xs">
                {r.pointInTimeRecoveryEnabled
                  ? <span className="text-green-400">enabled</span>
                  : <span className="text-gray-500">off</span>}
              </td>
              <td className="px-4 py-2 text-right text-gray-300">{fmt(monthly)}</td>
              <td className="px-4 py-2 text-right text-success font-semibold">{r.total_savings ? fmt(r.total_savings) : '—'}</td>
              <td className="px-4 py-2"><ActionCell row={r} /></td>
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
          <th className="px-4 py-2 text-left">Recommended Action</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(r => (
          <tr key={r.resource_id} className="border-t border-surface-border hover:bg-surface-hover">
            <td className="px-4 py-2 font-mono text-white">{r.name}</td>
            <td className="px-4 py-2"><span className={`text-xs px-2 py-0.5 rounded ${r.pricingModel === 'flat-rate' ? 'bg-blue-900/30 text-blue-400' : 'bg-amber-900/30 text-amber-400'}`}>{r.pricingModel}</span></td>
            <td className="px-4 py-2 text-right text-gray-300">{r.slotCommitment || '—'}</td>
            <td className="px-4 py-2">
              {r.slotCommitment
                ? <span className="text-xs text-gray-400">{Math.round(r.avgSlotUtilization || 0)}%</span>
                : <span className="text-gray-500">—</span>}
            </td>
            <td className="px-4 py-2 text-right text-gray-300">{(r.bytesScanned30dTb || 0).toFixed(1)} TB</td>
            <td className="px-4 py-2 text-right text-gray-300">{fmt(r.monthlyCost)}</td>
            <td className="px-4 py-2 text-right text-success font-semibold">{r.total_savings ? fmt(r.total_savings) : '—'}</td>
            <td className="px-4 py-2"><ActionCell row={r} /></td>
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
          <th className="px-4 py-2 text-right">$/mo</th>
          <th className="px-4 py-2 text-right">Savings</th>
          <th className="px-4 py-2 text-left">Recommended Action</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(r => (
          <tr key={r.resource_id} className="border-t border-surface-border hover:bg-surface-hover">
            <td className="px-4 py-2 font-mono text-white">{r.name}</td>
            <td className="px-4 py-2 text-gray-300">{r.tier}</td>
            <td className="px-4 py-2 text-right text-gray-300">{r.memorySizeGb} GB</td>
            <td className="px-4 py-2 text-right text-gray-300">{fmt(r.monthlyCost)}</td>
            <td className="px-4 py-2 text-right text-success font-semibold">{r.total_savings ? fmt(r.total_savings) : '—'}</td>
            <td className="px-4 py-2"><ActionCell row={r} /></td>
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
          <th className="px-4 py-2 text-right">$/mo</th>
          <th className="px-4 py-2 text-right">Savings</th>
          <th className="px-4 py-2 text-left">Recommended Action</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(r => (
          <tr key={r.resource_id} className="border-t border-surface-border hover:bg-surface-hover">
            <td className="px-4 py-2 font-mono text-white">{r.name}</td>
            <td className="px-4 py-2 text-gray-400">{r.region}</td>
            <td className="px-4 py-2 text-right text-gray-300">{fmt(r.monthlyCost)}</td>
            <td className="px-4 py-2 text-right text-success font-semibold">{r.total_savings ? fmt(r.total_savings) : '—'}</td>
            <td className="px-4 py-2"><ActionCell row={r} /></td>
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
          <th className="px-4 py-2 text-right">Nodes</th>
          <th className="px-4 py-2 text-right">Savings</th>
          <th className="px-4 py-2 text-left">Recommended Action</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(r => (
          <tr key={r.resource_id} className="border-t border-surface-border hover:bg-surface-hover">
            <td className="px-4 py-2 font-mono text-white">{r.name}</td>
            <td className="px-4 py-2 text-gray-400">{r.region}</td>
            <td className="px-4 py-2 text-right text-gray-300">{r.nodeCount}</td>
            <td className="px-4 py-2 text-right text-success font-semibold">{r.total_savings ? fmt(r.total_savings) : '—'}</td>
            <td className="px-4 py-2"><ActionCell row={r} /></td>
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
          <th className="px-4 py-2 text-right">Nodes</th>
          <th className="px-4 py-2 text-left">Autoscale</th>
          <th className="px-4 py-2 text-right">$/mo</th>
          <th className="px-4 py-2 text-right">Savings</th>
          <th className="px-4 py-2 text-left">Recommended Action</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(r => (
          <tr key={r.resource_id} className="border-t border-surface-border hover:bg-surface-hover">
            <td className="px-4 py-2 font-mono text-white">{r.name}</td>
            <td className="px-4 py-2 text-right text-gray-300">{r.currentNodeCount}</td>
            <td className="px-4 py-2">
              {r.autoscalingEnabled ? <span className="text-xs text-green-400">on</span> : <span className="text-xs text-gray-500">off</span>}
            </td>
            <td className="px-4 py-2 text-right text-gray-300">{fmt(r.monthlyCost)}</td>
            <td className="px-4 py-2 text-right text-success font-semibold">{r.total_savings ? fmt(r.total_savings) : '—'}</td>
            <td className="px-4 py-2"><ActionCell row={r} /></td>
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
    <div className="space-y-2 overflow-visible">
      {filtered.sort((a, b) => b.annual_savings - a.annual_savings).map(r => (
        <div key={r.category + r.subcategory} className="flex items-center justify-between text-sm bg-surface-hover rounded px-3 py-2">
          <span className="flex items-center gap-2 text-gray-300">
            {r.subcategory}
            <SubcategoryInfo subcategory={r.subcategory} />
          </span>
          <span className="flex items-center gap-4">
            <span className="text-xs text-gray-500">{r.count} rec{r.count !== 1 ? 's' : ''}</span>
            <span className="text-success font-semibold">{fmt(r.annual_savings)}</span>
          </span>
        </div>
      ))}
    </div>
  )
}
