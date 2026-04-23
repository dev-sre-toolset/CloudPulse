import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  ShieldAlert, ChevronDown, ChevronUp, Copy, Check, ExternalLink,
  Info, Terminal,
} from 'lucide-react'
import { devopsApi } from '../../services/api'
import MetricCard from '../../components/common/MetricCard'
import LoadingSpinner from '../../components/common/LoadingSpinner'
import SeverityBadge from '../../components/common/SeverityBadge'

// ── Severity sort weight ──────────────────────────────────────────────────────
const SEV_WEIGHT = { critical: 0, high: 1, medium: 2, low: 3 }
const sevSort = (a, b) =>
  (SEV_WEIGHT[a.severity?.toLowerCase()] ?? 9) -
  (SEV_WEIGHT[b.severity?.toLowerCase()] ?? 9)

// ── Copy button with 2-second checkmark ──────────────────────────────────────
function CopyButton({ text }) {
  const [copied, setCopied] = useState(false)
  const handleCopy = (e) => {
    e.stopPropagation()
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    })
  }
  return (
    <button
      onClick={handleCopy}
      title="Copy"
      className="p-1 rounded hover:bg-white/10 text-gray-500 hover:text-gray-300 transition-colors"
    >
      {copied
        ? <Check className="w-3 h-3 text-success" />
        : <Copy className="w-3 h-3" />}
    </button>
  )
}

// ── Single expandable finding row ─────────────────────────────────────────────
function FindingRow({ finding }) {
  const [open, setOpen] = useState(false)

  const cliSteps = finding.cli_steps || []
  const affectedResources = (finding.affected_resources || []).slice(0, 5)

  return (
    <div className="bg-surface-card border border-surface-border rounded-xl overflow-hidden mb-2">
      {/* Collapsed header */}
      <button
        className="w-full flex items-center gap-3 p-3 hover:bg-surface-hover cursor-pointer text-left transition-colors"
        onClick={() => setOpen((o) => !o)}
      >
        <SeverityBadge value={finding.severity} className="shrink-0" />

        <span className="font-mono text-xs text-gray-500 shrink-0 hidden sm:block">
          {finding.check_id}
        </span>

        <span className="text-xs text-white font-medium flex-1 min-w-0 truncate">
          {finding.title}
        </span>

        {finding.count > 0 && (
          <span className="shrink-0 text-xs px-2 py-0.5 rounded-full bg-surface-hover border border-surface-border text-gray-400 whitespace-nowrap">
            {finding.count} resource{finding.count !== 1 ? 's' : ''}
          </span>
        )}

        {open
          ? <ChevronUp className="w-4 h-4 text-gray-500 shrink-0" />
          : <ChevronDown className="w-4 h-4 text-gray-500 shrink-0" />}
      </button>

      {/* Expanded body */}
      {open && (
        <div className="px-4 pb-4 bg-surface border-t border-surface-border">
          {/* Finding details */}
          {finding.finding_details && (
            <p className="text-xs text-gray-400 italic mt-3 mb-3 leading-relaxed">
              {finding.finding_details}
            </p>
          )}

          {/* Affected Resources */}
          {affectedResources.length > 0 && (
            <div className="mb-4">
              <p className="text-xs text-gray-500 font-medium uppercase tracking-wider mb-2">
                Affected Resources
              </p>
              <div className="flex flex-wrap gap-2">
                {affectedResources.map((res) => (
                  <span
                    key={res.resource_id}
                    className="inline-flex items-center gap-1.5 text-xs px-2 py-1 rounded-md bg-surface-hover border border-surface-border text-gray-300"
                  >
                    <span className="font-medium">{res.name}</span>
                    <span className="text-gray-600">·</span>
                    <span className="text-gray-500">{res.region}</span>
                  </span>
                ))}
                {(finding.affected_resources || []).length > 5 && (
                  <span className="text-xs text-gray-600 self-center">
                    +{(finding.affected_resources || []).length - 5} more
                  </span>
                )}
              </div>
            </div>
          )}

          {/* Remediation Steps */}
          {cliSteps.length > 0 && (
            <div className="mb-4">
              <p className="text-xs text-gray-500 font-medium uppercase tracking-wider mb-2 flex items-center gap-1.5">
                <Terminal className="w-3 h-3" /> Remediation Steps
              </p>
              <div className="bg-black/30 border border-surface-border rounded-lg p-3 font-mono text-xs text-green-400 mt-1 space-y-1">
                {cliSteps.map((step, idx) => {
                  const isComment = step.trimStart().startsWith('#')
                  return (
                    <div key={idx} className="flex items-start gap-2 group">
                      <span className={`flex-1 whitespace-pre-wrap break-all ${isComment ? 'text-gray-500 italic' : 'text-green-400'}`}>
                        {step}
                      </span>
                      {!isComment && (
                        <span className="opacity-0 group-hover:opacity-100 transition-opacity shrink-0">
                          <CopyButton text={step} />
                        </span>
                      )}
                    </div>
                  )
                })}
              </div>
            </div>
          )}

          {/* External remediation link */}
          {finding.remediation_link && (
            <a
              href={finding.remediation_link}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 text-xs text-brand-light hover:underline"
            >
              <ExternalLink className="w-3 h-3" />
              View full remediation guide
            </a>
          )}
        </div>
      )}
    </div>
  )
}

// ── Main Page ─────────────────────────────────────────────────────────────────
export default function DevOpsSecurity() {
  const [activeCategory, setActiveCategory] = useState('All')

  const { data, isLoading, error } = useQuery({
    queryKey: ['devops-security'],
    queryFn: () => devopsApi.getSecurity().then((r) => r.data),
    staleTime: 60_000,
  })

  if (isLoading) return <LoadingSpinner text="Loading security findings…" />
  if (error)     return <div className="text-danger p-4 text-sm">Error loading security data: {error.message}</div>

  const { findings = [], by_category = {}, summary = {} } = data

  const categories = ['All', ...Object.keys(by_category)]

  const medLow = (summary.medium || 0) + (summary.low || 0)

  // Build visible findings list
  const visibleFindings =
    activeCategory === 'All'
      ? [...findings].sort(sevSort)
      : [...(by_category[activeCategory] || [])].sort(sevSort)

  return (
    <div className="space-y-6">
      {/* Page title */}
      <div className="flex items-start gap-3">
        <div className="p-2 rounded-lg bg-surface-card border border-surface-border text-danger">
          <ShieldAlert className="w-5 h-5" />
        </div>
        <div>
          <h1 className="text-lg font-bold text-white">Security Vulnerabilities</h1>
          <p className="text-xs text-gray-500 mt-0.5">
            Click any finding to see exact remediation commands
          </p>
        </div>
      </div>

      {/* AI Assist banner */}
      <div className="flex items-center gap-2 px-4 py-2.5 bg-brand/10 border border-brand/20 rounded-xl text-xs text-brand-light">
        <Info className="w-4 h-4 shrink-0" />
        The AI Assist can help you understand and execute these fixes — click{' '}
        <span className="font-semibold">AI Assist</span> in the sidebar.
      </div>

      {/* Metric cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          title="Total Findings"
          icon={ShieldAlert}
          value={summary.total ?? 0}
          sub="Across all categories"
          color="info"
        />
        <MetricCard
          title="Critical"
          icon={ShieldAlert}
          value={summary.critical ?? 0}
          sub="Immediate action required"
          color="danger"
        />
        <MetricCard
          title="High"
          icon={ShieldAlert}
          value={summary.high ?? 0}
          sub="Address within 24h"
          color="warning"
        />
        <MetricCard
          title="Medium + Low"
          icon={ShieldAlert}
          value={medLow}
          sub={`${summary.medium ?? 0} medium · ${summary.low ?? 0} low`}
          color="brand"
        />
      </div>

      {/* Category filter tabs */}
      <div className="flex flex-wrap gap-2">
        {categories.map((cat) => {
          const count =
            cat === 'All'
              ? findings.length
              : (by_category[cat] || []).length
          const isActive = activeCategory === cat
          return (
            <button
              key={cat}
              onClick={() => setActiveCategory(cat)}
              className={`text-xs px-3 py-1.5 rounded-lg border transition-colors flex items-center gap-1.5 ${
                isActive
                  ? 'bg-brand/20 border-brand/40 text-brand-light font-medium'
                  : 'bg-surface-card border-surface-border text-gray-400 hover:bg-surface-hover hover:text-white'
              }`}
            >
              {cat}
              <span className={`px-1.5 py-0.5 rounded-full text-[10px] font-mono ${
                isActive ? 'bg-brand/30 text-brand-light' : 'bg-surface-hover text-gray-500'
              }`}>
                {count}
              </span>
            </button>
          )
        })}
      </div>

      {/* Findings list */}
      <div>
        {visibleFindings.length === 0 ? (
          <div className="flex items-center justify-center h-32 text-gray-500 text-sm">
            No findings in this category.
          </div>
        ) : (
          visibleFindings.map((finding) => (
            <FindingRow key={finding.check_id} finding={finding} />
          ))
        )}
      </div>
    </div>
  )
}
