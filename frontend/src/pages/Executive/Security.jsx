import { useQuery } from '@tanstack/react-query'
import {
  ShieldAlert, AlertTriangle, AlertCircle, Info,
  CheckCircle2, ShieldCheck,
} from 'lucide-react'
import { executiveApi } from '../../services/api'
import MetricCard from '../../components/common/MetricCard'
import LoadingSpinner from '../../components/common/LoadingSpinner'
import SeverityBadge from '../../components/common/SeverityBadge'

// ── Helpers ────────────────────────────────────────────────────────────────────
const RISK_BANNER = {
  CRITICAL: {
    bg:   'bg-red-900/30 border-red-800',
    text: 'text-red-400',
    icon: AlertCircle,
    label: 'Critical Risk — Immediate action required across your infrastructure.',
  },
  HIGH: {
    bg:   'bg-amber-900/30 border-amber-800',
    text: 'text-amber-400',
    icon: AlertTriangle,
    label: 'High Risk — Significant vulnerabilities detected. Prioritise remediation.',
  },
  MEDIUM: {
    bg:   'bg-blue-900/30 border-blue-800',
    text: 'text-blue-400',
    icon: Info,
    label: 'Medium Risk — Moderate vulnerabilities present. Review and address promptly.',
  },
}

function irsColor(score) {
  if (score >= 75) return 'text-success'
  if (score >= 50) return 'text-warning'
  return 'text-danger'
}

function irsColorMetric(score) {
  if (score >= 75) return 'success'
  if (score >= 50) return 'warning'
  return 'danger'
}

// ── Risk Rating Banner ─────────────────────────────────────────────────────────
function RiskBanner({ rating }) {
  const style = RISK_BANNER[rating] || RISK_BANNER.MEDIUM
  const Icon  = style.icon
  return (
    <div className={`flex items-center gap-3 rounded-xl border px-5 py-4 ${style.bg}`}>
      <Icon className={`w-5 h-5 shrink-0 ${style.text}`} />
      <div>
        <span className={`text-sm font-semibold ${style.text}`}>{rating} RISK</span>
        <span className="text-sm text-gray-400 ml-2">{style.label}</span>
      </div>
    </div>
  )
}

// ── Category Card ──────────────────────────────────────────────────────────────
function CategoryCard({ cat }) {
  return (
    <div className="bg-surface-card border border-surface-border rounded-xl p-5 space-y-3">
      <p className="text-sm font-semibold text-white leading-snug">{cat.category}</p>
      <div className="flex flex-wrap gap-2">
        {cat.critical > 0 && (
          <div className="flex items-center gap-1.5 bg-red-900/40 border border-red-800 rounded-lg px-3 py-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-red-400 shrink-0" />
            <span className="text-xs text-red-400 font-medium">{cat.critical} Critical</span>
          </div>
        )}
        {cat.high > 0 && (
          <div className="flex items-center gap-1.5 bg-orange-900/40 border border-orange-800 rounded-lg px-3 py-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-orange-400 shrink-0" />
            <span className="text-xs text-orange-400 font-medium">{cat.high} High</span>
          </div>
        )}
        {cat.medium > 0 && (
          <div className="flex items-center gap-1.5 bg-amber-900/40 border border-amber-800 rounded-lg px-3 py-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-amber-400 shrink-0" />
            <span className="text-xs text-amber-400 font-medium">{cat.medium} Medium</span>
          </div>
        )}
        {cat.low > 0 && (
          <div className="flex items-center gap-1.5 bg-blue-900/40 border border-blue-800 rounded-lg px-3 py-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-blue-400 shrink-0" />
            <span className="text-xs text-blue-400 font-medium">{cat.low} Low</span>
          </div>
        )}
      </div>
      <div className="pt-1 border-t border-surface-border flex items-center justify-between text-xs">
        <span className="text-gray-500">Total checks</span>
        <span className="text-gray-400 font-mono">{cat.total}</span>
      </div>
    </div>
  )
}

// ── IRS Score Breakdown ────────────────────────────────────────────────────────
function IrsBreakdown({ irs }) {
  const scoreClass = irsColor(irs.score ?? 0)
  const passRate   = (irs.pass_rate ?? 0).toFixed(1)

  return (
    <div className="bg-surface-card border border-surface-border rounded-xl p-5 space-y-5">
      <div className="flex items-center gap-3">
        <ShieldCheck className="w-5 h-5 text-brand-light shrink-0" />
        <h2 className="text-sm font-semibold text-white">IRS Score Breakdown</h2>
      </div>

      <div className="flex items-end gap-3">
        <span className={`text-6xl font-black leading-none ${scoreClass}`}>
          {irs.score ?? 0}
        </span>
        <span className="text-gray-500 text-lg mb-1">/100</span>
        <span className={`ml-2 mb-2 text-xs font-medium px-2 py-0.5 rounded-full border
          ${(irs.score ?? 0) >= 75
            ? 'bg-green-900/40 text-green-400 border-green-800'
            : (irs.score ?? 0) >= 50
            ? 'bg-amber-900/40 text-amber-400 border-amber-800'
            : 'bg-red-900/40   text-red-400   border-red-800'}`}>
          {(irs.score ?? 0) >= 75 ? 'Good' : (irs.score ?? 0) >= 50 ? 'Fair' : 'Poor'}
        </span>
      </div>

      {/* Pass-rate bar */}
      <div className="space-y-1.5">
        <div className="flex justify-between text-xs">
          <span className="text-gray-500">Pass Rate</span>
          <span className="text-white font-mono font-semibold">{passRate}%</span>
        </div>
        <div className="h-2 bg-surface rounded-full overflow-hidden">
          <div
            className={`h-full rounded-full transition-all ${
              (irs.pass_rate ?? 0) >= 75 ? 'bg-success' : (irs.pass_rate ?? 0) >= 50 ? 'bg-warning' : 'bg-danger'
            }`}
            style={{ width: `${Math.min(irs.pass_rate ?? 0, 100)}%` }}
          />
        </div>
      </div>

      {/* Stat grid */}
      <div className="grid grid-cols-2 gap-3 text-xs">
        {[
          { label: 'Total Checks', value: irs.total_checks ?? 0, color: 'text-white' },
          { label: 'Passed',       value: irs.passed       ?? 0, color: 'text-success' },
          { label: 'Failed',       value: irs.failed       ?? 0, color: 'text-danger' },
          { label: 'Critical',     value: irs.critical_count ?? 0, color: 'text-red-400' },
        ].map(({ label, value, color }) => (
          <div
            key={label}
            className="bg-surface-hover border border-surface-border rounded-lg px-3 py-2.5 flex flex-col gap-0.5"
          >
            <span className="text-gray-500 text-xs">{label}</span>
            <span className={`text-xl font-bold ${color}`}>{value}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

// ── Main Page ──────────────────────────────────────────────────────────────────
export default function SecurityPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ['executive-security'],
    queryFn:  () => executiveApi.getSecurity().then((r) => r.data),
    staleTime: 5 * 60 * 1000,
  })

  if (isLoading) return <LoadingSpinner text="Loading security overview…" />
  if (error) {
    return (
      <div className="flex items-center gap-3 text-red-400 bg-red-900/20 border border-red-800 rounded-xl p-4">
        <AlertCircle className="w-5 h-5 shrink-0" />
        <span className="text-sm">Failed to load security data: {error.message}</span>
      </div>
    )
  }

  const irs      = data?.irs      || {}
  const overall  = data?.overall  || {}
  const byCategory     = data?.by_category          || []
  const findings       = (data?.top_critical_findings || []).slice(0, 8)
  const riskRating     = data?.risk_rating || 'MEDIUM'

  const irsMetricColor = irsColorMetric(irs.score ?? 0)

  return (
    <div className="space-y-8">

      {/* ── Page Header ── */}
      <div className="flex items-center gap-3">
        <div className="p-2 bg-surface-card border border-surface-border rounded-lg text-danger">
          <ShieldAlert className="w-5 h-5" />
        </div>
        <div>
          <h1 className="text-xl font-bold text-white">Security Vulnerabilities</h1>
          <p className="text-xs text-gray-500 mt-0.5">Infrastructure risk assessment and compliance overview</p>
        </div>
      </div>

      {/* ── Risk Rating Banner ── */}
      <RiskBanner rating={riskRating} />

      {/* ── KPI Row ── */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          title="IRS Score"
          icon={ShieldCheck}
          value={`${irs.score ?? 0}/100`}
          sub="Infrastructure Risk Score"
          color={irsMetricColor}
        />
        <MetricCard
          title="Pass Rate"
          icon={CheckCircle2}
          value={`${(overall.pass_rate ?? 0).toFixed(1)}%`}
          sub={`${overall.passed ?? 0} of ${overall.total_checks ?? 0} checks`}
          color="success"
        />
        <MetricCard
          title="Critical Issues"
          icon={AlertCircle}
          value={overall.critical ?? 0}
          sub="Require immediate action"
          color="danger"
        />
        <MetricCard
          title="High Issues"
          icon={AlertTriangle}
          value={overall.high ?? 0}
          sub="Require prompt attention"
          color="warning"
        />
      </div>

      {/* ── Main content: categories + IRS breakdown ── */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">

        {/* Category grid — 2-col within this 2/3 area */}
        <div className="lg:col-span-2 space-y-4">
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-brand-light" />
            <h2 className="text-sm font-semibold text-white">Security by Category</h2>
            <span className="ml-auto text-xs text-gray-500">{byCategory.length} categories</span>
          </div>
          {byCategory.length > 0 ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {byCategory.map((cat, i) => (
                <CategoryCard key={cat.category ?? i} cat={cat} />
              ))}
            </div>
          ) : (
            <div className="bg-surface-card border border-surface-border rounded-xl p-8 text-center">
              <p className="text-sm text-gray-500">No category data available.</p>
            </div>
          )}
        </div>

        {/* IRS score breakdown — right col */}
        <div>
          <IrsBreakdown irs={irs} />
        </div>
      </div>

      {/* ── Top Critical & High Findings ── */}
      <section>
        <div className="flex items-center gap-2 mb-4">
          <AlertCircle className="w-4 h-4 text-danger" />
          <h2 className="text-sm font-semibold text-white">Top Critical &amp; High Findings</h2>
          {findings.length > 0 && (
            <span className="ml-auto text-xs text-gray-500">Top {findings.length} findings</span>
          )}
        </div>
        <div className="bg-surface-card border border-surface-border rounded-xl overflow-hidden">
          {findings.length > 0 ? (
            <>
              <ul className="divide-y divide-surface-border">
                {findings.map((f, i) => (
                  <li
                    key={f.check_id ?? i}
                    className="flex items-center gap-4 px-5 py-3.5 hover:bg-surface-hover transition-colors"
                  >
                    {/* Check ID badge */}
                    <span className="font-mono text-xs bg-surface-hover border border-surface-border text-gray-400 px-2 py-0.5 rounded shrink-0">
                      {f.check_id}
                    </span>
                    {/* Title */}
                    <span className="text-sm text-gray-300 flex-1 min-w-0 truncate" title={f.title}>
                      {f.title}
                    </span>
                    {/* Severity badge */}
                    <SeverityBadge value={f.severity} className="shrink-0" />
                  </li>
                ))}
              </ul>
              <div className="px-5 py-3 border-t border-surface-border bg-surface-hover">
                <p className="text-xs text-gray-500 flex items-center gap-2">
                  <Info className="w-3.5 h-3.5 shrink-0" />
                  Contact your Engineering Lead for detailed remediation planning.
                </p>
              </div>
            </>
          ) : (
            <div className="p-8 text-center">
              <CheckCircle2 className="w-8 h-8 text-success mx-auto mb-2 opacity-60" />
              <p className="text-sm text-gray-500">No critical or high findings at this time.</p>
            </div>
          )}
        </div>
      </section>

      {/* ── Overall Severity Distribution ── */}
      {(overall.total_checks ?? 0) > 0 && (
        <section>
          <div className="flex items-center gap-2 mb-4">
            <ShieldCheck className="w-4 h-4 text-brand-light" />
            <h2 className="text-sm font-semibold text-white">Overall Severity Distribution</h2>
          </div>
          <div className="bg-surface-card border border-surface-border rounded-xl p-5">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs">
              {[
                { label: 'Critical', value: overall.critical ?? 0, bg: 'bg-red-900/40',    border: 'border-red-800',    text: 'text-red-400' },
                { label: 'High',     value: overall.high     ?? 0, bg: 'bg-orange-900/40', border: 'border-orange-800', text: 'text-orange-400' },
                { label: 'Medium',   value: overall.medium   ?? 0, bg: 'bg-amber-900/40',  border: 'border-amber-800',  text: 'text-amber-400' },
                { label: 'Low',      value: overall.low      ?? 0, bg: 'bg-blue-900/40',   border: 'border-blue-800',   text: 'text-blue-400' },
              ].map(({ label, value, bg, border, text }) => (
                <div
                  key={label}
                  className={`${bg} border ${border} rounded-xl p-4 flex flex-col items-center gap-1`}
                >
                  <span className={`text-3xl font-black ${text}`}>{value}</span>
                  <span className="text-gray-400">{label}</span>
                </div>
              ))}
            </div>
            <div className="mt-4 space-y-1.5">
              <div className="flex justify-between text-xs text-gray-500 mb-1.5">
                <span>Severity breakdown</span>
                <span>{overall.total_checks} total checks</span>
              </div>
              <div className="flex h-2.5 rounded-full overflow-hidden gap-0.5">
                {[
                  { value: overall.critical ?? 0, color: 'bg-red-500' },
                  { value: overall.high     ?? 0, color: 'bg-orange-400' },
                  { value: overall.medium   ?? 0, color: 'bg-amber-400' },
                  { value: overall.low      ?? 0, color: 'bg-blue-400' },
                  { value: overall.passed   ?? 0, color: 'bg-green-500' },
                ]
                  .filter((seg) => seg.value > 0)
                  .map((seg, i) => (
                    <div
                      key={i}
                      className={`h-full ${seg.color} transition-all`}
                      style={{ width: `${(seg.value / (overall.total_checks || 1)) * 100}%` }}
                    />
                  ))}
              </div>
              <div className="flex gap-4 flex-wrap pt-1">
                {[
                  { label: 'Passed',   color: 'bg-green-500' },
                  { label: 'Low',      color: 'bg-blue-400' },
                  { label: 'Medium',   color: 'bg-amber-400' },
                  { label: 'High',     color: 'bg-orange-400' },
                  { label: 'Critical', color: 'bg-red-500' },
                ].map(({ label, color }) => (
                  <div key={label} className="flex items-center gap-1.5 text-xs text-gray-500">
                    <span className={`w-2 h-2 rounded-full shrink-0 ${color}`} />
                    {label}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </section>
      )}

    </div>
  )
}
