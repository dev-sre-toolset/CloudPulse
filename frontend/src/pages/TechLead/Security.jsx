import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  LineChart,
  Line,
  ResponsiveContainer,
  Tooltip,
} from 'recharts'
import { ShieldAlert, AlertOctagon, AlertTriangle, ListTodo, CheckCircle2 } from 'lucide-react'
import { techleadApi } from '../../services/api'
import MetricCard from '../../components/common/MetricCard'
import LoadingSpinner from '../../components/common/LoadingSpinner'
import SeverityBadge from '../../components/common/SeverityBadge'

// ── Priority bucket config ─────────────────────────────────────────────────────

const PRIORITY_CONFIG = {
  'P0 – Immediate': {
    color: 'text-red-400',
    border: 'border-red-900/40',
    bg:     'bg-red-950/20',
    badge:  'bg-red-900/30 text-red-400 border border-red-800/40',
    dot:    '#ef4444',
  },
  'P1 – This Sprint': {
    color: 'text-orange-400',
    border: 'border-orange-900/40',
    bg:     'bg-orange-950/20',
    badge:  'bg-orange-900/30 text-orange-400 border border-orange-800/40',
    dot:    '#f97316',
  },
  'P2 – Next Sprint': {
    color: 'text-amber-400',
    border: 'border-amber-900/40',
    bg:     'bg-amber-950/20',
    badge:  'bg-amber-900/30 text-amber-400 border border-amber-800/40',
    dot:    '#f59e0b',
  },
  'P3 – Backlog': {
    color: 'text-gray-400',
    border: 'border-gray-800/40',
    bg:     'bg-surface-card',
    badge:  'bg-surface text-gray-500 border border-surface-border',
    dot:    '#6b7280',
  },
}

const PRIORITY_ORDER = [
  'P0 – Immediate',
  'P1 – This Sprint',
  'P2 – Next Sprint',
  'P3 – Backlog',
]

// ── Mini trend chart tooltip ──────────────────────────────────────────────────

function TrendTooltip({ active, payload }) {
  if (!active || !payload || !payload.length) return null
  const { date, pass_rate } = payload[0].payload
  return (
    <div className="bg-surface border border-surface-border rounded-lg px-2.5 py-1.5 text-xs shadow-lg">
      <p className="text-gray-400">{date}</p>
      <p className="text-brand-light font-mono">{pass_rate?.toFixed(1)}%</p>
    </div>
  )
}

// ── Finding Card ──────────────────────────────────────────────────────────────

function FindingCard({ finding, isExpanded, onToggle }) {
  return (
    <div
      role="button"
      tabIndex={0}
      onClick={onToggle}
      onKeyDown={(e) => e.key === 'Enter' && onToggle()}
      className="bg-surface rounded-lg p-2.5 border border-surface-border cursor-pointer hover:border-gray-500 transition-colors focus:outline-none focus:border-gray-500"
    >
      {/* Top row: badge + check_id */}
      <div className="flex items-center gap-2 mb-1.5 flex-wrap">
        <SeverityBadge value={finding.severity} />
        <span className="font-mono text-[10px] text-gray-500">{finding.check_id}</span>
      </div>

      {/* Title */}
      <p className="text-xs text-white leading-snug mb-1.5">{finding.title}</p>

      {/* Meta row */}
      <div className="flex items-center justify-between gap-2 flex-wrap">
        {finding.effort_estimate && (
          <span className="text-[10px] bg-surface border border-surface-border rounded px-1.5 py-0.5 text-gray-400">
            {finding.effort_estimate}
          </span>
        )}
        {finding.affected_resources != null && (
          <span className="text-[10px] text-gray-600">
            {finding.affected_resources} resource{finding.affected_resources !== 1 ? 's' : ''}
          </span>
        )}
      </div>

      {/* Expanded detail */}
      {isExpanded && (
        <div className="mt-2.5 pt-2.5 border-t border-surface-border space-y-2">
          {finding.finding_details && (
            <p className="text-[11px] text-gray-400 leading-relaxed">
              {finding.finding_details}
            </p>
          )}
          {finding.remediation_link && (
            <a
              href={finding.remediation_link}
              target="_blank"
              rel="noopener noreferrer"
              onClick={(e) => e.stopPropagation()}
              className="inline-flex items-center gap-1 text-[11px] text-brand-light hover:underline"
            >
              View remediation guide →
            </a>
          )}
        </div>
      )}
    </div>
  )
}

// ── Priority Column ───────────────────────────────────────────────────────────

function PriorityColumn({ priority, findings, expandedId, onToggle }) {
  const cfg = PRIORITY_CONFIG[priority] || PRIORITY_CONFIG['P3 – Backlog']
  const label = priority.split(' – ')[1] || priority

  return (
    <div className={`rounded-xl border ${cfg.border} ${cfg.bg} p-3 flex flex-col gap-2`}>
      {/* Column header */}
      <div className="flex items-center justify-between mb-1">
        <span className={`text-xs font-semibold uppercase tracking-wider ${cfg.color}`}>
          {label}
        </span>
        <span className={`text-[11px] px-1.5 py-0.5 rounded font-mono ${cfg.badge}`}>
          {findings.length}
        </span>
      </div>

      {/* Cards */}
      {findings.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-6 gap-2">
          <CheckCircle2 className="w-5 h-5 text-gray-700" />
          <p className="text-xs text-gray-700">None</p>
        </div>
      ) : (
        <div className="space-y-2 overflow-y-auto max-h-[520px] pr-0.5">
          {findings.map((f) => (
            <FindingCard
              key={f.check_id}
              finding={f}
              isExpanded={expandedId === f.check_id}
              onToggle={() => onToggle(f.check_id)}
            />
          ))}
        </div>
      )}
    </div>
  )
}

// ── Main Page ─────────────────────────────────────────────────────────────────

export default function Security() {
  const [expandedId, setExpandedId] = useState(null)

  const { data, isLoading, error } = useQuery({
    queryKey: ['techlead-security'],
    queryFn: () => techleadApi.getSecurity().then((r) => r.data),
    staleTime: 5 * 60 * 1000,
  })

  const handleToggle = (checkId) => {
    setExpandedId((prev) => (prev === checkId ? null : checkId))
  }

  if (isLoading) return <LoadingSpinner text="Loading security data…" />
  if (error) return <div className="text-red-400 p-6">Error: {error.message}</div>

  const {
    irs = {},
    compliance_trend = [],
    priority_buckets = {},
    summary = {},
  } = data || {}

  // Build buckets safely — fall back to empty array for missing keys
  const buckets = PRIORITY_ORDER.reduce((acc, p) => {
    acc[p] = priority_buckets[p] || []
    return acc
  }, {})

  // Downsample trend for the sparkline to keep it snappy
  const trendData = compliance_trend.filter((_, i) => i % 2 === 0)

  const irsColor =
    (irs.score ?? 0) >= 75 ? 'success' : (irs.score ?? 0) >= 50 ? 'warning' : 'danger'

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex items-center gap-3">
        <div className="p-2 rounded-lg bg-surface-card border border-surface-border">
          <ShieldAlert className="w-5 h-5 text-danger" />
        </div>
        <div>
          <h1 className="text-lg font-bold text-white">Security Vulnerabilities</h1>
          <p className="text-xs text-gray-500">
            With effort estimates and sprint planning
          </p>
        </div>
      </div>

      {/* Metric Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          title="IRS Score"
          icon={ShieldAlert}
          value={`${(irs.score ?? 0).toFixed(0)}/100`}
          sub={`${irs.pass_rate?.toFixed(1) ?? '—'}% pass rate · ${irs.total_checks ?? 0} checks`}
          color={irsColor}
        />
        <MetricCard
          title="Total Findings"
          icon={ListTodo}
          value={summary.total_findings ?? 0}
          sub={`${irs.passed ?? 0} passed · ${irs.failed ?? 0} failed`}
          color="danger"
        />
        <MetricCard
          title="Immediate (P0)"
          icon={AlertOctagon}
          value={summary.immediate ?? 0}
          sub="Requires action today"
          color="danger"
        />
        <MetricCard
          title="This Sprint (P1)"
          icon={AlertTriangle}
          value={summary.this_sprint ?? 0}
          sub="Current sprint scope"
          color="warning"
        />
      </div>

      {/* Compliance Trend Sparkline */}
      {trendData.length > 1 && (
        <div className="bg-surface-card border border-surface-border rounded-xl px-5 pt-4 pb-3">
          <div className="flex items-center justify-between mb-2">
            <p className="text-xs text-gray-500 uppercase tracking-wider font-medium">
              Compliance Pass Rate — Trend
            </p>
            {trendData.length > 0 && (
              <span className="font-mono text-xs text-brand-light">
                {trendData[trendData.length - 1]?.pass_rate?.toFixed(1)}%
              </span>
            )}
          </div>
          <ResponsiveContainer width="100%" height={80}>
            <LineChart data={trendData} margin={{ top: 4, right: 4, bottom: 0, left: 4 }}>
              <Tooltip content={<TrendTooltip />} />
              <Line
                type="monotone"
                dataKey="pass_rate"
                stroke="#6366f1"
                strokeWidth={2}
                dot={false}
                activeDot={{ r: 3, fill: '#6366f1', strokeWidth: 0 }}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Priority Buckets — 4 columns */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {PRIORITY_ORDER.map((priority) => (
          <PriorityColumn
            key={priority}
            priority={priority}
            findings={buckets[priority]}
            expandedId={expandedId}
            onToggle={handleToggle}
          />
        ))}
      </div>
    </div>
  )
}
