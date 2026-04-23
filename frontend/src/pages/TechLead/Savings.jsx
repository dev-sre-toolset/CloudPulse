import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { TrendingDown, Cpu, Zap, Archive, Clock } from 'lucide-react'
import { techleadApi } from '../../services/api'
import MetricCard from '../../components/common/MetricCard'
import LoadingSpinner from '../../components/common/LoadingSpinner'

const fmt = (n) =>
  n >= 1_000_000
    ? `$${(n / 1_000_000).toFixed(1)}M`
    : n >= 1_000
    ? `$${(n / 1_000).toFixed(0)}K`
    : `$${(n || 0).toFixed(0)}`

const TABS = [
  { key: 'idle',       label: 'Idle Resources' },
  { key: 'spot',       label: 'Spot Candidates' },
  { key: 'deprecated', label: 'Deprecated Infra' },
  { key: 'cud',        label: 'CUD Eligible' },
]

const EFFORT_COLORS = {
  low:    'bg-green-900/30 text-green-400 border border-green-800/40',
  medium: 'bg-amber-900/30 text-amber-400 border border-amber-800/40',
  high:   'bg-red-900/30 text-red-400 border border-red-800/40',
}

function TableShell({ children }) {
  return (
    <div className="bg-surface-card border border-surface-border rounded-xl overflow-hidden">
      {children}
    </div>
  )
}

function Th({ children, className = '' }) {
  return (
    <th
      className={`bg-surface text-xs text-gray-500 uppercase tracking-wider px-4 py-3 text-left font-medium whitespace-nowrap ${className}`}
    >
      {children}
    </th>
  )
}

function Td({ children, className = '' }) {
  return (
    <td className={`px-4 py-3 text-xs text-gray-300 whitespace-nowrap ${className}`}>
      {children}
    </td>
  )
}

function ScrollBody({ children }) {
  return (
    <div className="overflow-y-auto max-h-[420px]">
      <table className="w-full min-w-max">{children}</table>
    </div>
  )
}

function UtilBar({ value, danger }) {
  const color =
    danger ? '#ef4444' : value < 30 ? '#f59e0b' : '#22c55e'
  return (
    <div className="flex items-center gap-2 min-w-[80px]">
      <div className="flex-1 h-1.5 bg-surface rounded-full overflow-hidden">
        <div
          className="h-full rounded-full"
          style={{ width: `${Math.min(value, 100)}%`, background: color }}
        />
      </div>
      <span className="font-mono text-xs" style={{ color }}>
        {value?.toFixed(1)}%
      </span>
    </div>
  )
}

function IdleTab({ rows }) {
  if (!rows || rows.length === 0) {
    return (
      <p className="text-sm text-gray-500 text-center py-10">
        No idle resources detected.
      </p>
    )
  }

  return (
    <TableShell>
      <table className="w-full min-w-max">
        <thead>
          <tr>
            <Th>Name</Th>
            <Th>Region</Th>
            <Th>Machine Type</Th>
            <Th>CPU %</Th>
            <Th>Mem %</Th>
            <Th>Annual Waste</Th>
            <Th>Action</Th>
          </tr>
        </thead>
      </table>
      <ScrollBody>
        <tbody className="divide-y divide-surface-border">
          {rows.map((r) => {
            const isGhost = r.cpu_util < 5 && r.mem_util < 5
            return (
              <tr
                key={r.resource_id}
                className={`border-t border-surface-border hover:bg-surface-hover transition-colors ${
                  isGhost ? 'bg-red-950/20' : ''
                }`}
              >
                <Td>
                  <span className="font-mono text-xs text-white">{r.name}</span>
                  {isGhost && (
                    <span className="ml-2 text-[10px] px-1.5 py-0.5 rounded bg-red-900/40 text-red-400 border border-red-800/40">
                      ghost
                    </span>
                  )}
                </Td>
                <Td>{r.region}</Td>
                <Td>
                  <span className="font-mono text-gray-400">{r.machine_type}</span>
                </Td>
                <Td>
                  <UtilBar value={r.cpu_util} danger={isGhost} />
                </Td>
                <Td>
                  <UtilBar value={r.mem_util} danger={isGhost} />
                </Td>
                <Td>
                  <span className={`font-mono font-semibold ${isGhost ? 'text-red-400' : 'text-warning'}`}>
                    {fmt(r.annual_waste)}
                  </span>
                </Td>
                <Td>
                  <span className="text-[11px] text-gray-400 bg-surface px-2 py-1 rounded border border-surface-border">
                    {r.action}
                  </span>
                </Td>
              </tr>
            )
          })}
        </tbody>
      </ScrollBody>
    </TableShell>
  )
}

function SpotTab({ rows }) {
  if (!rows || rows.length === 0) {
    return (
      <p className="text-sm text-gray-500 text-center py-10">
        No spot candidates identified.
      </p>
    )
  }

  const sorted = [...rows]
    .sort((a, b) => b.annual_savings - a.annual_savings)
    .slice(0, 20)

  return (
    <TableShell>
      <table className="w-full min-w-max">
        <thead>
          <tr>
            <Th>Name</Th>
            <Th>Region</Th>
            <Th>Machine Type</Th>
            <Th>Current Hourly</Th>
            <Th>Spot Hourly</Th>
            <Th>Annual Savings</Th>
          </tr>
        </thead>
      </table>
      <ScrollBody>
        <tbody className="divide-y divide-surface-border">
          {sorted.map((r) => (
            <tr
              key={r.resource_id}
              className="border-t border-surface-border hover:bg-surface-hover transition-colors"
            >
              <Td>
                <span className="font-mono text-xs text-white">{r.name}</span>
              </Td>
              <Td>{r.region}</Td>
              <Td>
                <span className="font-mono text-gray-400">{r.machine_type}</span>
              </Td>
              <Td>
                <span className="font-mono">${r.hourly_cost?.toFixed(4)}</span>
              </Td>
              <Td>
                <span className="font-mono text-success">
                  ~${r.estimated_spot_hourly?.toFixed(4)}
                </span>
              </Td>
              <Td>
                <span className="font-mono font-semibold text-success">
                  {fmt(r.annual_savings)}
                </span>
              </Td>
            </tr>
          ))}
        </tbody>
      </ScrollBody>
    </TableShell>
  )
}

function DeprecatedTab({ rows }) {
  if (!rows || rows.length === 0) {
    return (
      <p className="text-sm text-gray-500 text-center py-10">
        No deprecated infrastructure found.
      </p>
    )
  }

  return (
    <TableShell>
      <table className="w-full min-w-max">
        <thead>
          <tr>
            <Th>Name</Th>
            <Th>Region</Th>
            <Th>Current → Recommended</Th>
            <Th>Migration Effort</Th>
            <Th>Annual Savings</Th>
            <Th>Perf Note</Th>
          </tr>
        </thead>
      </table>
      <ScrollBody>
        <tbody className="divide-y divide-surface-border">
          {rows.map((r) => {
            const effortKey = (r.migration_effort || '').toLowerCase()
            const effortCls = EFFORT_COLORS[effortKey] || EFFORT_COLORS.medium
            return (
              <tr
                key={r.resource_id}
                className="border-t border-surface-border hover:bg-surface-hover transition-colors"
              >
                <Td>
                  <span className="font-mono text-xs text-white">{r.name}</span>
                </Td>
                <Td>{r.region}</Td>
                <Td>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="font-mono text-gray-400 text-[11px]">{r.current_type}</span>
                    <span className="text-gray-600">→</span>
                    <span className="font-mono text-brand-light text-[11px]">{r.recommended_type}</span>
                  </span>
                </Td>
                <Td>
                  <span className={`text-[11px] px-2 py-0.5 rounded font-medium capitalize ${effortCls}`}>
                    {r.migration_effort}
                  </span>
                </Td>
                <Td>
                  <span className="font-mono font-semibold text-success">
                    {fmt(r.annual_savings)}
                  </span>
                </Td>
                <Td>
                  <span className="text-gray-400 max-w-[200px] truncate block" title={r.perf_note}>
                    {r.perf_note}
                  </span>
                </Td>
              </tr>
            )
          })}
        </tbody>
      </ScrollBody>
    </TableShell>
  )
}

function CudTab({ rows }) {
  if (!rows || rows.length === 0) {
    return (
      <p className="text-sm text-gray-500 text-center py-10">
        No CUD-eligible resources found.
      </p>
    )
  }

  return (
    <TableShell>
      <table className="w-full min-w-max">
        <thead>
          <tr>
            <Th>Name</Th>
            <Th>Region</Th>
            <Th>Machine Type</Th>
            <Th>Avg CPU %</Th>
            <Th>Hourly Cost</Th>
            <Th>1yr CUD Savings</Th>
          </tr>
        </thead>
      </table>
      <ScrollBody>
        <tbody className="divide-y divide-surface-border">
          {rows.map((r) => (
            <tr
              key={r.resource_id}
              className="border-t border-surface-border hover:bg-surface-hover transition-colors"
            >
              <Td>
                <span className="font-mono text-xs text-white">{r.name}</span>
              </Td>
              <Td>{r.region}</Td>
              <Td>
                <span className="font-mono text-gray-400">{r.machine_type}</span>
              </Td>
              <Td>
                <UtilBar value={r.avg_cpu} danger={false} />
              </Td>
              <Td>
                <span className="font-mono">${r.hourly_cost?.toFixed(4)}</span>
              </Td>
              <Td>
                <span className="font-mono font-semibold text-info">
                  {fmt(r.annual_savings_1yr_cud)}
                </span>
              </Td>
            </tr>
          ))}
        </tbody>
      </ScrollBody>
    </TableShell>
  )
}

export default function Savings() {
  const [activeTab, setActiveTab] = useState('idle')

  const { data, isLoading, error } = useQuery({
    queryKey: ['techlead-savings'],
    queryFn: () => techleadApi.getSavings().then((r) => r.data),
    staleTime: 5 * 60 * 1000,
  })

  if (isLoading) return <LoadingSpinner text="Loading savings opportunities…" />
  if (error) return <div className="text-red-400 p-6">Error: {error.message}</div>

  const {
    summary = {},
    idle_resources = [],
    spot_candidates = [],
    deprecated_resources = [],
    cud_candidates = [],
  } = data || {}

  const tabCounts = {
    idle:       idle_resources.length,
    spot:       spot_candidates.length,
    deprecated: deprecated_resources.length,
    cud:        cud_candidates.length,
  }

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex items-center gap-3">
        <div className="p-2 rounded-lg bg-surface-card border border-surface-border">
          <TrendingDown className="w-5 h-5 text-success" />
        </div>
        <div>
          <h1 className="text-lg font-bold text-white">Saving Opportunities</h1>
          <p className="text-xs text-gray-500">
            Idle resources, spot migration, deprecated infra, and committed use discounts
          </p>
        </div>
      </div>

      {/* Metric Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          title="Idle Resources"
          icon={Cpu}
          value={summary.idle_count ?? 0}
          sub={`Annual waste: ${fmt(summary.idle_annual_waste ?? 0)}`}
          color="danger"
        />
        <MetricCard
          title="Spot Candidates"
          icon={Zap}
          value={summary.spot_candidate_count ?? 0}
          sub={`Est. savings: ${fmt(summary.spot_annual_savings ?? 0)}/yr`}
          color="warning"
        />
        <MetricCard
          title="Deprecated Infra"
          icon={Archive}
          value={summary.deprecated_count ?? 0}
          sub={`Est. savings: ${fmt(summary.deprecated_annual_savings ?? 0)}/yr`}
          color="info"
        />
        <MetricCard
          title="CUD Eligible"
          icon={Clock}
          value={summary.cud_eligible_count ?? 0}
          sub="Committed use discount"
          color="brand"
        />
      </div>

      {/* Tab Bar */}
      <div className="bg-surface-card border border-surface-border rounded-xl p-1 flex gap-1 overflow-x-auto">
        {TABS.map((tab) => (
          <button
            key={tab.key}
            onClick={() => setActiveTab(tab.key)}
            className={`flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-colors whitespace-nowrap flex-1 justify-center ${
              activeTab === tab.key
                ? 'bg-brand/20 text-brand-light border border-brand/30'
                : 'text-gray-500 hover:text-gray-300 hover:bg-surface-hover'
            }`}
          >
            {tab.label}
            <span
              className={`text-[11px] px-1.5 py-0.5 rounded font-mono ${
                activeTab === tab.key
                  ? 'bg-brand/30 text-brand-light'
                  : 'bg-surface text-gray-600'
              }`}
            >
              {tabCounts[tab.key]}
            </span>
          </button>
        ))}
      </div>

      {/* Tab Content */}
      <div>
        {activeTab === 'idle'       && <IdleTab rows={idle_resources} />}
        {activeTab === 'spot'       && <SpotTab rows={spot_candidates} />}
        {activeTab === 'deprecated' && <DeprecatedTab rows={deprecated_resources} />}
        {activeTab === 'cud'        && <CudTab rows={cud_candidates} />}
      </div>
    </div>
  )
}
