import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  ShieldCheck, AlertTriangle, Activity, DollarSign,
  Database, Server, HardDrive, Network, Cloud, ChevronRight,
} from 'lucide-react'
import { techleadApi } from '../../services/api'
import MetricCard from '../../components/common/MetricCard'
import LoadingSpinner from '../../components/common/LoadingSpinner'

const fmt = (n) =>
  n == null ? '—' :
  n >= 1_000_000 ? `$${(n / 1_000_000).toFixed(1)}M` :
  n >= 1_000     ? `$${(n / 1_000).toFixed(1)}K` :
                   `$${(+n).toFixed(0)}`

// Reliability findings are *architectural gaps* — better redundancy usually
// costs more, so we render cost_delta in amber/orange (not green) to make the
// trade-off obvious to the Engineering Lead.
const AREA_META = {
  database_ha:         { label: 'Database HA',          icon: Database, accent: 'text-sky-300' },
  database_backup:     { label: 'Backup & Recovery',    icon: HardDrive, accent: 'text-sky-300' },
  gke_ha:              { label: 'GKE Control Plane',    icon: Server,   accent: 'text-indigo-300' },
  gke_capacity:        { label: 'GKE Capacity Safety',  icon: Server,   accent: 'text-indigo-300' },
  cache_ha:            { label: 'Cache Replication',    icon: Activity, accent: 'text-pink-300' },
  network_multiregion: { label: 'Multi-region Failover', icon: Network,  accent: 'text-emerald-300' },
  storage_versioning:  { label: 'Storage Versioning',   icon: Cloud,    accent: 'text-amber-300' },
}

const SEV_BADGE = {
  high:   'bg-red-900/30    text-red-300    border border-red-800/50',
  medium: 'bg-amber-900/30  text-amber-300  border border-amber-800/50',
  low:    'bg-blue-900/30   text-blue-300   border border-blue-800/50',
}

export default function Reliability() {
  const { data, isLoading, error } = useQuery({
    queryKey: ['techlead-reliability'],
    queryFn: () => techleadApi.getReliability().then((r) => r.data),
  })
  const [areaFilter, setAreaFilter] = useState('all')

  if (isLoading) return <LoadingSpinner text="Analysing reliability posture…" />
  if (error)     return <div className="text-danger p-6">Failed to load reliability analysis.</div>

  const { summary = {}, findings = [], by_area = {} } = data || {}

  const filtered = areaFilter === 'all'
    ? findings
    : findings.filter((f) => f.area === areaFilter)

  const areas = Object.keys(by_area)

  return (
    <div className="p-6 space-y-6">
      <header>
        <h1 className="text-2xl font-bold text-white">Reliability Improvements</h1>
        <p className="text-gray-400 text-sm max-w-3xl">
          Architectural gaps that reduce resilience to zone/region outages, data loss, or capacity saturation.
          These recommendations typically <span className="text-amber-300 font-medium">increase</span> spend —
          weigh the <code className="text-xs">cost_delta</code> against your RTO/RPO goals.
        </p>
      </header>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard title="Total Gaps"          value={summary.total_findings ?? 0}         sub="across all areas"       icon={AlertTriangle} color="warning" />
        <MetricCard title="HA Gaps"             value={summary.ha_gaps ?? 0}                sub="DB, GKE, Cache"         icon={ShieldCheck}   color="danger" />
        <MetricCard title="Backup / DR Gaps"    value={summary.backup_gaps ?? 0}            sub="PITR / retention"       icon={HardDrive}     color="info" />
        <MetricCard title="Est. Cost to Close"  value={fmt(summary.estimated_cost_add_annual)} sub="annualised, if all adopted" icon={DollarSign} color="warning" />
      </div>

      {/* Area filters */}
      {areas.length > 0 && (
        <div className="flex gap-2 flex-wrap border-b border-surface-border pb-2">
          <button onClick={() => setAreaFilter('all')}
            className={`px-3 py-1.5 rounded text-sm font-medium transition-colors
              ${areaFilter === 'all' ? 'bg-brand/20 text-brand-light' : 'text-gray-400 hover:bg-surface-hover'}`}>
            All <span className="text-xs text-gray-500">({findings.length})</span>
          </button>
          {areas.map((a) => {
            const meta = AREA_META[a] || { label: a, icon: Activity }
            const Icon = meta.icon
            return (
              <button key={a} onClick={() => setAreaFilter(a)}
                className={`flex items-center gap-2 px-3 py-1.5 rounded text-sm font-medium transition-colors
                  ${areaFilter === a ? 'bg-brand/20 text-brand-light' : 'text-gray-400 hover:bg-surface-hover'}`}>
                <Icon className="w-4 h-4" />
                {meta.label}
                <span className="text-xs text-gray-500">({by_area[a].length})</span>
              </button>
            )
          })}
        </div>
      )}

      {/* Findings */}
      <div className="space-y-3">
        {filtered.length === 0 && (
          <div className="bg-surface-card border border-surface-border rounded-xl p-8 text-center text-gray-500 text-sm">
            No reliability gaps detected in this area — your architecture meets the baseline HA / DR posture.
          </div>
        )}
        {filtered.map((f, idx) => {
          const meta = AREA_META[f.area] || { label: f.area, icon: Activity, accent: 'text-gray-300' }
          const Icon = meta.icon
          return (
            <article
              key={`${f.area}-${idx}`}
              className="bg-surface-card border border-surface-border rounded-xl p-5 flex gap-4"
            >
              <div className={`shrink-0 p-2.5 rounded-lg bg-surface-hover ${meta.accent}`}>
                <Icon className="w-5 h-5" />
              </div>
              <div className="flex-1 min-w-0 space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-xs text-gray-500 uppercase tracking-wider">{meta.label}</p>
                    <h3 className="text-base font-semibold text-white mt-0.5">{f.title}</h3>
                    <p className="text-xs text-gray-500 mt-0.5">
                      {f.resource_name} {f.region && `· ${f.region}`}
                    </p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <span className={`text-xs px-2 py-0.5 rounded-full uppercase font-semibold ${SEV_BADGE[f.severity] || SEV_BADGE.low}`}>
                      {f.severity}
                    </span>
                    {f.cost_delta_annual > 0 && (
                      <span className="text-xs px-2 py-0.5 rounded-full bg-amber-900/20 text-amber-300 border border-amber-800/40">
                        +{fmt(f.cost_delta_annual)}/yr
                      </span>
                    )}
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-sm">
                  <div className="bg-surface-hover rounded-lg p-3">
                    <p className="text-[11px] uppercase tracking-wide text-gray-500 mb-1">Why it matters</p>
                    <p className="text-gray-300 text-xs leading-relaxed">{f.why}</p>
                  </div>
                  <div className="bg-surface-hover rounded-lg p-3">
                    <p className="text-[11px] uppercase tracking-wide text-gray-500 mb-1">RTO / RPO impact</p>
                    <p className="text-gray-300 text-xs leading-relaxed">{f.rto_rpo_impact}</p>
                  </div>
                </div>

                <div className="bg-surface rounded-lg p-3 border border-surface-border">
                  <p className="text-[11px] uppercase tracking-wide text-gray-500 mb-1 flex items-center gap-1">
                    <ChevronRight className="w-3 h-3" /> Architectural change
                  </p>
                  <p className="text-gray-200 text-xs leading-relaxed whitespace-pre-line">{f.architectural_change}</p>
                </div>
              </div>
            </article>
          )
        })}
      </div>
    </div>
  )
}
