import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import {
  Zap, ChevronDown, ChevronUp, Copy, Check,
  Trash2, ArrowDown, Database, Server,
} from 'lucide-react'
import { devopsApi } from '../../services/api'
import MetricCard from '../../components/common/MetricCard'
import LoadingSpinner from '../../components/common/LoadingSpinner'

// ── Helpers ───────────────────────────────────────────────────────────────────
const fmt = (n) =>
  n >= 1_000_000
    ? `$${(n / 1_000_000).toFixed(1)}M`
    : n >= 1_000
    ? `$${(n / 1_000).toFixed(0)}K`
    : `$${(n || 0).toFixed(0)}`

const ACTION_COLORS = {
  shutdown: {
    bg: 'bg-red-900/20',
    border: 'border-red-800/40',
    text: 'text-red-400',
    icon: Trash2,
  },
  rightsize: {
    bg: 'bg-amber-900/20',
    border: 'border-amber-800/40',
    text: 'text-amber-400',
    icon: ArrowDown,
  },
  spot: {
    bg: 'bg-purple-900/20',
    border: 'border-purple-800/40',
    text: 'text-purple-400',
    icon: Zap,
  },
  storage: {
    bg: 'bg-blue-900/20',
    border: 'border-blue-800/40',
    text: 'text-blue-400',
    icon: Database,
  },
}

const STATUS_STYLE = {
  RUNNING:    'bg-green-900/30 text-green-400 border-green-800/40',
  TERMINATED: 'bg-red-900/30 text-red-400 border-red-800/40',
  STAGING:    'bg-amber-900/30 text-amber-400 border-amber-800/40',
}

// ── Copy button with 2-second feedback ───────────────────────────────────────
function CopyButton({ text, className = '' }) {
  const [copied, setCopied] = useState(false)
  const handle = (e) => {
    e.stopPropagation()
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    })
  }
  return (
    <button
      onClick={handle}
      title="Copy"
      className={`p-1 rounded hover:bg-white/10 text-gray-500 hover:text-gray-300 transition-colors ${className}`}
    >
      {copied
        ? <Check className="w-3 h-3 text-success" />
        : <Copy className="w-3 h-3" />}
    </button>
  )
}

// ── Action row inside a resource card ────────────────────────────────────────
function ActionRow({ action }) {
  const [cliOpen, setCliOpen] = useState(false)
  const color = ACTION_COLORS[action.type] || ACTION_COLORS.storage
  const Icon = color.icon

  return (
    <div className={`rounded-lg border ${color.border} ${color.bg} p-2`}>
      <div className="flex items-start gap-2">
        <Icon className={`w-3.5 h-3.5 mt-0.5 shrink-0 ${color.text}`} />
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className={`text-xs font-medium ${color.text}`}>{action.label}</span>
            {action.annual_savings > 0 && (
              <span className="text-xs font-mono text-success font-semibold">
                {fmt(action.annual_savings)}/yr
              </span>
            )}
          </div>
          {action.detail && (
            <p className="text-[10px] text-gray-500 mt-0.5 leading-relaxed">{action.detail}</p>
          )}
        </div>
        {action.cli && (
          <button
            onClick={() => setCliOpen((o) => !o)}
            className={`text-[10px] px-2 py-0.5 rounded border ${color.border} ${color.text} hover:bg-white/5 transition-colors shrink-0 whitespace-nowrap`}
          >
            {cliOpen ? 'Hide CLI' : 'View CLI'}
          </button>
        )}
      </div>
      {cliOpen && action.cli && (
        <div className="mt-2 bg-black/40 border border-surface-border rounded-lg p-2 flex items-start gap-2">
          <pre className="flex-1 text-[10px] font-mono text-green-400 whitespace-pre-wrap break-all leading-relaxed">
            {action.cli}
          </pre>
          <CopyButton text={action.cli} className="shrink-0 mt-0.5" />
        </div>
      )}
    </div>
  )
}

// ── Resource card ─────────────────────────────────────────────────────────────
function ResourceCard({ resource }) {
  const statusKey = (resource.status || '').toUpperCase()
  const statusStyle = STATUS_STYLE[statusKey] || 'bg-gray-800/40 text-gray-400 border-gray-700/40'

  return (
    <div className="bg-surface-card border border-surface-border rounded-xl p-4 flex flex-col gap-3">
      {/* Header */}
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-mono text-xs font-bold text-white truncate">{resource.name}</p>
          <p className="text-[10px] text-gray-500 mt-0.5">{resource.machine_type}</p>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <span className={`text-[10px] px-1.5 py-0.5 rounded border font-medium ${statusStyle}`}>
            {resource.status}
          </span>
          <span className="text-[10px] px-1.5 py-0.5 rounded border border-surface-border bg-surface-hover text-gray-400">
            {resource.region}
          </span>
        </div>
      </div>

      {/* Stats row */}
      <div className="flex items-center gap-2 flex-wrap">
        <span className="text-[10px] px-2 py-0.5 rounded bg-surface-hover border border-surface-border text-gray-300">
          CPU <span className="font-mono font-semibold text-white">{(resource.cpu_util ?? 0).toFixed(1)}%</span>
        </span>
        <span className="text-[10px] px-2 py-0.5 rounded bg-surface-hover border border-surface-border text-gray-300">
          Mem <span className="font-mono font-semibold text-white">{(resource.mem_util ?? 0).toFixed(1)}%</span>
        </span>
        <span className="text-[10px] px-2 py-0.5 rounded bg-surface-hover border border-surface-border text-gray-300">
          <span className="font-mono font-semibold text-white">${(resource.hourly_cost ?? 0).toFixed(3)}</span>/hr
        </span>
        {resource.is_spot && (
          <span className="text-[10px] px-1.5 py-0.5 rounded bg-purple-900/30 border border-purple-800/40 text-purple-400">
            SPOT
          </span>
        )}
      </div>

      {/* Actions */}
      {(resource.actions || []).length > 0 && (
        <div className="space-y-1.5">
          {resource.actions.map((action, idx) => (
            <ActionRow key={idx} action={action} />
          ))}
        </div>
      )}

      {/* Total savings footer */}
      {resource.total_annual_savings > 0 && (
        <div className="flex items-center justify-end pt-1 border-t border-surface-border">
          <span className="text-xs text-gray-500">Total potential:</span>
          <span className="text-xs font-mono font-bold text-success ml-1.5">
            {fmt(resource.total_annual_savings)}/yr
          </span>
        </div>
      )}
    </div>
  )
}

// ── Game collapsible section ───────────────────────────────────────────────────
function GameSection({ game, resources, totalAnnualSavings }) {
  const [collapsed, setCollapsed] = useState(false)

  return (
    <div className="bg-surface-card border border-surface-border rounded-xl overflow-hidden">
      {/* Section header */}
      <button
        className="w-full flex items-center gap-3 px-5 py-3.5 hover:bg-surface-hover transition-colors text-left"
        onClick={() => setCollapsed((c) => !c)}
      >
        <Server className="w-4 h-4 text-brand-light shrink-0" />
        <span className="text-sm font-semibold text-white flex-1 min-w-0 truncate">{game}</span>

        <div className="flex items-center gap-2 shrink-0">
          {totalAnnualSavings > 0 && (
            <span className="text-xs font-mono font-bold text-success bg-success/10 border border-success/20 px-2 py-0.5 rounded-full">
              {fmt(totalAnnualSavings)}/yr
            </span>
          )}
          <span className="text-xs text-gray-500 bg-surface-hover border border-surface-border px-2 py-0.5 rounded-full">
            {resources.length} resource{resources.length !== 1 ? 's' : ''}
          </span>
          {collapsed
            ? <ChevronDown className="w-4 h-4 text-gray-500" />
            : <ChevronUp className="w-4 h-4 text-gray-500" />}
        </div>
      </button>

      {/* Resource grid */}
      {!collapsed && (
        <div className="p-4 border-t border-surface-border">
          {resources.length === 0 ? (
            <p className="text-xs text-gray-500 text-center py-4">No matching resources.</p>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {resources.map((res) => (
                <ResourceCard key={res.resource_id} resource={res} />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

// ── Main Page ─────────────────────────────────────────────────────────────────
export default function DevOpsOptimise() {
  const [searchParams] = useSearchParams()
  const [gameFilter,   setGameFilter]   = useState('All')
  const [regionFilter, setRegionFilter] = useState('All')
  const [actionFilter, setActionFilter] = useState(searchParams.get('action') || 'All')

  // Build query params
  const params = {}
  if (gameFilter   !== 'All') params.game   = gameFilter
  if (regionFilter !== 'All') params.region = regionFilter
  if (actionFilter !== 'All') params.action = actionFilter.toLowerCase()

  const { data, isLoading, error } = useQuery({
    queryKey: ['devops-optimise', gameFilter, regionFilter, actionFilter],
    queryFn:  () => devopsApi.getOptimise(params).then((r) => r.data),
    staleTime: 60_000,
    keepPreviousData: true,
  })

  if (isLoading) return <LoadingSpinner text="Loading optimisation data…" />
  if (error)     return <div className="text-danger p-4 text-sm">Error loading data: {error.message}</div>

  const {
    by_game = [],
    summary = {},
    total_annual_savings = 0,
    games = [],
    regions = [],
  } = data

  const ACTION_TYPES = ['All', 'Shutdown', 'Right-size', 'Spot', 'Storage']

  return (
    <div className="space-y-6">
      {/* Page title */}
      <div className="flex items-start gap-3">
        <div className="p-2 rounded-lg bg-surface-card border border-surface-border text-brand-light">
          <Zap className="w-5 h-5" />
        </div>
        <div>
          <h1 className="text-lg font-bold text-white">Optimise</h1>
          <p className="text-xs text-gray-500 mt-0.5">
            Resources requiring action, grouped by game/service
          </p>
        </div>
      </div>

      {/* Metric cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          title="Total Annual Savings"
          icon={Zap}
          value={fmt(total_annual_savings)}
          sub="If all actions applied"
          color="success"
        />
        <MetricCard
          title="Shutdown Candidates"
          icon={Trash2}
          value={summary.shutdown_candidates ?? 0}
          sub="Idle / unused instances"
          color="danger"
        />
        <MetricCard
          title="Right-size Candidates"
          icon={ArrowDown}
          value={summary.rightsize_candidates ?? 0}
          sub="Over-provisioned machines"
          color="warning"
        />
        <MetricCard
          title="Spot Opportunities"
          icon={Zap}
          value={summary.spot_candidates ?? 0}
          sub="Convertible to spot pricing"
          color="brand"
        />
      </div>

      {/* Filter bar */}
      <div className="flex flex-wrap items-center gap-3 p-4 bg-surface-card border border-surface-border rounded-xl">
        {/* Game dropdown */}
        <div className="flex items-center gap-2">
          <label className="text-xs text-gray-500 whitespace-nowrap">Game</label>
          <select
            value={gameFilter}
            onChange={(e) => setGameFilter(e.target.value)}
            className="bg-surface border border-surface-border text-white text-xs rounded-lg px-2.5 py-1.5 focus:outline-none focus:border-brand transition-colors"
          >
            <option value="All">All Games</option>
            {games.map((g) => <option key={g} value={g}>{g}</option>)}
          </select>
        </div>

        {/* Region dropdown */}
        <div className="flex items-center gap-2">
          <label className="text-xs text-gray-500 whitespace-nowrap">Region</label>
          <select
            value={regionFilter}
            onChange={(e) => setRegionFilter(e.target.value)}
            className="bg-surface border border-surface-border text-white text-xs rounded-lg px-2.5 py-1.5 focus:outline-none focus:border-brand transition-colors"
          >
            <option value="All">All Regions</option>
            {regions.map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
        </div>

        {/* Action type filter */}
        <div className="flex items-center gap-1.5 flex-wrap">
          <span className="text-xs text-gray-500">Action</span>
          {ACTION_TYPES.map((type) => (
            <button
              key={type}
              onClick={() => setActionFilter(type)}
              className={`text-xs px-3 py-1 rounded-lg border transition-colors ${
                actionFilter === type
                  ? 'bg-brand/20 border-brand/40 text-brand-light font-medium'
                  : 'bg-surface border-surface-border text-gray-400 hover:bg-surface-hover hover:text-white'
              }`}
            >
              {type}
            </button>
          ))}
        </div>
      </div>

      {/* Game sections */}
      {by_game.length === 0 ? (
        <div className="flex items-center justify-center h-40 text-gray-500 text-sm bg-surface-card border border-surface-border rounded-xl">
          No resources match the selected filters.
        </div>
      ) : (
        <div className="space-y-4">
          {by_game.map((gameGroup) => (
            <GameSection
              key={gameGroup.game}
              game={gameGroup.game}
              resources={gameGroup.resources || []}
              totalAnnualSavings={gameGroup.total_annual_savings || 0}
            />
          ))}
        </div>
      )}
    </div>
  )
}
