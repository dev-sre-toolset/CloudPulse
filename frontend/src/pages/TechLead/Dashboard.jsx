import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
} from 'recharts'
import { Shield, AlertTriangle, Server, Cpu, Plus } from 'lucide-react'
import { techleadApi } from '../../services/api'
import MetricCard from '../../components/common/MetricCard'
import LoadingSpinner from '../../components/common/LoadingSpinner'
import SeverityBadge from '../../components/common/SeverityBadge'
import ResourceDetailModal from '../../components/ResourceDetailModal'
import TaskCreationModal from '../../components/TaskCreationModal'
import CostTrendPanel from '../../components/CostTrendPanel'

const SEV_COLORS = { critical: '#ef4444', high: '#f97316', medium: '#f59e0b', low: '#3b82f6' }
const GPU_GRADIENT = (util) => util > 80 ? '#22c55e' : util > 50 ? '#f59e0b' : '#ef4444'

function IRSGauge({ score }) {
  const color = score >= 75 ? '#22c55e' : score >= 50 ? '#f59e0b' : '#ef4444'
  return (
    <div className="flex flex-col items-center justify-center py-4">
      <div className="relative w-32 h-32">
        <svg viewBox="0 0 120 120" className="w-full h-full -rotate-90">
          <circle cx="60" cy="60" r="50" fill="none" stroke="#2a2d3a" strokeWidth="10" />
          <circle cx="60" cy="60" r="50" fill="none" stroke={color} strokeWidth="10"
            strokeDasharray={`${(score / 100) * 314} 314`}
            strokeLinecap="round" className="transition-all duration-700" />
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-3xl font-bold" style={{ color }}>{score?.toFixed(0)}</span>
          <span className="text-xs text-gray-500">/100</span>
        </div>
      </div>
      <p className="text-sm text-gray-400 mt-2">Infrastructure Reliability Score</p>
    </div>
  )
}

function KanbanCard({ rec, onCreateTask }) {
  return (
    <div className="bg-surface rounded-lg p-3 border border-surface-border hover:border-gray-600 transition-colors">
      <p className="text-xs text-white font-medium leading-snug line-clamp-2 mb-1.5">{rec.title}</p>
      <div className="flex items-center justify-between">
        <span className="text-xs text-gray-600 font-mono">{rec.agent_source}</span>
        <span className={`text-xs px-1.5 py-0.5 rounded font-mono ${
          rec.status === 'new' ? 'text-brand-light bg-brand/10' : 'text-gray-500 bg-surface-border'
        }`}>{rec.status}</span>
      </div>
      <button
        onClick={() => onCreateTask?.({ recommendation_id: rec.rec_id, rec_title: rec.title })}
        className="mt-2 text-xs text-gray-600 hover:text-brand-light flex items-center gap-1 transition-colors"
      >
        <Plus className="w-3 h-3" /> Create Task
      </button>
    </div>
  )
}

export default function TechLeadDashboard() {
  const [selectedResource, setSelectedResource] = useState(null)
  const [createTask, setCreateTask]             = useState(null)
  const [kanbanView, setKanbanView]             = useState('severity')

  const { data, isLoading, error } = useQuery({
    queryKey: ['techlead'],
    queryFn:  () => techleadApi.getDashboard().then((r) => r.data),
  })

  if (isLoading) return <LoadingSpinner text="Loading engineering lead data…" />
  if (error)     return <div className="text-red-400 p-4">Error: {error.message}</div>

  const { reliability_score, compliance_trend_data, security_alerts,
          kanban, kanban_by_category, gpu_heatmap, kpis } = data

  const kanbanCols = ['critical', 'high', 'medium', 'low']
  const categoryCols = [
    { key: 'managed_scaling',       label: 'Managed Scaling' },
    { key: 'instance_optimization', label: 'Instance Optimise' },
    { key: 'storage_management',    label: 'Storage Mgmt' },
    { key: 'network_optimization',  label: 'Network' },
    { key: 'commitment',            label: 'Commitment' },
    { key: 'automation',            label: 'Automation' },
    { key: 'security',              label: 'Security' },
  ]
  const trendData  = (compliance_trend_data || []).filter((_, i) => i % 3 === 0)

  return (
    <div className="space-y-6">
      {selectedResource && (
        <ResourceDetailModal
          resourceId={selectedResource.id}
          initialTab={selectedResource.tab}
          onClose={() => setSelectedResource(null)}
          onCreateTask={(prefill) => { setSelectedResource(null); setCreateTask(prefill) }}
        />
      )}
      {createTask && (
        <TaskCreationModal prefill={createTask} onClose={() => setCreateTask(null)} />
      )}

      {/* KPI Row */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard title="Reliability Score"  icon={Shield}        value={`${reliability_score?.score?.toFixed(0) ?? '—'}/100`} color={reliability_score?.score >= 75 ? 'success' : 'warning'} />
        <MetricCard title="Total Resources"    icon={Server}        value={kpis?.total_resources ?? '—'}         color="info" />
        <MetricCard title="Critical Issues"    icon={AlertTriangle} value={kpis?.open_critical ?? 0}              color="danger" />
        <MetricCard title="GKE EOL Warnings"   icon={Cpu}           value={kpis?.gke_eol_warnings?.length ?? 0}  color="warning" />
      </div>

      {/* Month-over-month cost trend + new infrastructure breakdown */}
      <CostTrendPanel months={14} />

      {/* IRS + Compliance Trend */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="bg-surface-card border border-surface-border rounded-xl p-5">
          <IRSGauge score={reliability_score?.score ?? 0} />
          <div className="mt-4 space-y-2 text-xs">
            {[
              { label: 'Security Posture',  val: reliability_score?.components?.security_posture },
              { label: 'Misconfig Penalty', val: reliability_score?.components?.misconfig_penalty },
              { label: 'Compliance Trend',  val: reliability_score?.components?.compliance_trend },
            ].map(({ label, val }) => (
              <div key={label} className="flex justify-between">
                <span className="text-gray-500">{label}</span>
                <span className="text-white font-mono">{val?.toFixed(1) ?? '—'}</span>
              </div>
            ))}
            <hr className="border-surface-border" />
            <div className="flex justify-between">
              <span className="text-gray-500">Pass Rate</span>
              <span className="text-success font-mono">{reliability_score?.pass_rate?.toFixed(1)}%</span>
            </div>
          </div>
        </div>
        <div className="lg:col-span-2 bg-surface-card border border-surface-border rounded-xl p-5">
          <h2 className="text-sm font-semibold text-white mb-4">CIS Compliance Pass Rate — 90 Days</h2>
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={trendData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#2a2d3a" />
              <XAxis dataKey="date" stroke="#4b5563" tick={{ fontSize: 10 }} interval={8} />
              <YAxis stroke="#4b5563" tick={{ fontSize: 11 }} domain={[0, 100]} tickFormatter={(v) => `${v}%`} />
              <Tooltip
                contentStyle={{ background: '#1a1d27', border: '1px solid #2a2d3a' }}
                formatter={(v) => [`${v}%`, 'Pass Rate']}
              />
              <Line type="monotone" dataKey="pass_rate" stroke="#6366f1" strokeWidth={2} dot={false} name="Pass Rate %" />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Security Alerts — clickable rows */}
      <div className="bg-surface-card border border-surface-border rounded-xl p-5">
        <h2 className="text-sm font-semibold text-white mb-3 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-red-400" />
          Top 5 Critical Security Alerts
          <span className="text-xs text-gray-500 font-normal ml-1">— click to view resource detail</span>
        </h2>
        <div className="space-y-2">
          {(security_alerts || []).slice(0, 5).map((alert) => (
            <button
              key={alert.rec_id}
              onClick={() => alert.resource_id && setSelectedResource({ id: alert.resource_id, tab: 'compliance' })}
              className={`w-full text-left flex items-start gap-3 p-3 bg-surface-hover rounded-lg border border-red-900/30 transition-colors ${
                alert.resource_id ? 'hover:border-red-500/50 hover:bg-red-900/10 cursor-pointer' : 'cursor-default'
              }`}
            >
              <SeverityBadge value={alert.severity} className="shrink-0 mt-0.5" />
              <div className="min-w-0 flex-1">
                <p className="text-xs text-white font-medium line-clamp-1">{alert.title}</p>
                <p className="text-xs text-gray-500 mt-0.5 line-clamp-2">
                  {(alert.description || '').replace(/\*\*/g, '').slice(0, 120)}…
                </p>
              </div>
              {alert.resource_id && (
                <span className="text-xs text-brand-light shrink-0 opacity-60">View →</span>
              )}
            </button>
          ))}
          {(!security_alerts || security_alerts.length === 0) && (
            <p className="text-sm text-success text-center py-4">✓ No critical alerts</p>
          )}
        </div>
      </div>

      {/* Kanban Board — with Create Task button */}
      <div className="bg-surface-card border border-surface-border rounded-xl p-5">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-sm font-semibold text-white">Upgrade Project Backlog</h2>
          <div className="flex gap-1 text-xs">
            <button
              onClick={() => setKanbanView('severity')}
              className={`px-2 py-1 rounded ${kanbanView === 'severity' ? 'bg-brand/20 text-brand-light' : 'text-gray-500 hover:bg-surface-hover'}`}>
              By severity
            </button>
            <button
              onClick={() => setKanbanView('category')}
              className={`px-2 py-1 rounded ${kanbanView === 'category' ? 'bg-brand/20 text-brand-light' : 'text-gray-500 hover:bg-surface-hover'}`}>
              By category
            </button>
          </div>
        </div>
        {kanbanView === 'severity' ? (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            {kanbanCols.map((sev) => (
              <div key={sev}>
                <div className="flex items-center justify-between mb-2 px-1">
                  <span className="text-xs font-semibold uppercase tracking-wider"
                    style={{ color: SEV_COLORS[sev] || '#9ca3af' }}>{sev}</span>
                  <span className="text-xs text-gray-600 bg-surface px-1.5 py-0.5 rounded">
                    {(kanban?.[sev] || []).length}
                  </span>
                </div>
                <div className="space-y-1.5">
                  {(kanban?.[sev] || []).map((rec) => (
                    <KanbanCard key={rec.rec_id} rec={rec} onCreateTask={setCreateTask} />
                  ))}
                  {(kanban?.[sev] || []).length === 0 && (
                    <p className="text-xs text-gray-700 text-center py-4">None</p>
                  )}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 xl:grid-cols-7 gap-3">
            {categoryCols.map(({ key, label }) => (
              <div key={key}>
                <div className="flex items-center justify-between mb-2 px-1">
                  <span className="text-xs font-semibold uppercase tracking-wider text-gray-400">{label}</span>
                  <span className="text-xs text-gray-600 bg-surface px-1.5 py-0.5 rounded">
                    {(kanban_by_category?.[key] || []).length}
                  </span>
                </div>
                <div className="space-y-1.5">
                  {(kanban_by_category?.[key] || []).slice(0, 8).map((rec) => (
                    <KanbanCard key={rec.rec_id} rec={rec} onCreateTask={setCreateTask} />
                  ))}
                  {(kanban_by_category?.[key] || []).length === 0 && (
                    <p className="text-xs text-gray-700 text-center py-4">None</p>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* GPU Heatmap — clickable cards */}
      {gpu_heatmap && gpu_heatmap.length > 0 && (
        <div className="bg-surface-card border border-surface-border rounded-xl p-5">
          <h2 className="text-sm font-semibold text-white mb-4">
            GPU Utilization Heatmap
            <span className="text-xs text-gray-500 font-normal ml-2">— click to view metrics</span>
          </h2>
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
            {gpu_heatmap.map((g) => (
              <button
                key={g.name}
                onClick={() => g.resource_id && setSelectedResource({ id: g.resource_id, tab: 'metrics' })}
                className={`bg-surface-hover rounded-lg p-3 border border-surface-border text-left ${
                  g.resource_id ? 'hover:border-brand/50 cursor-pointer transition-colors' : 'cursor-default'
                }`}
              >
                <p className="text-xs font-mono text-white truncate mb-1">{g.name}</p>
                <p className="text-xs text-gray-500 mb-2">{g.region} · {g.gpu_type}</p>
                <div className="flex items-center gap-2">
                  <div className="flex-1 h-2 bg-surface rounded-full overflow-hidden">
                    <div className="h-full rounded-full transition-all"
                      style={{ width: `${g.gpu_util}%`, background: GPU_GRADIENT(g.gpu_util) }} />
                  </div>
                  <span className="text-xs font-mono" style={{ color: GPU_GRADIENT(g.gpu_util) }}>
                    {g.gpu_util?.toFixed(1)}%
                  </span>
                </div>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* GKE EOL Warning */}
      {kpis?.gke_eol_warnings?.length > 0 && (
        <div className="bg-orange-900/20 border border-orange-800/40 rounded-xl p-4">
          <h3 className="text-sm font-semibold text-orange-400 mb-2">⚠ GKE Clusters Approaching EOL</h3>
          <div className="space-y-1">
            {kpis.gke_eol_warnings.map((c) => (
              <div key={c.name} className="flex items-center justify-between text-xs">
                <span className="font-mono text-white">{c.name}</span>
                <span className="text-gray-400">{c.region} · v{c.version} · EOL: {c.eol_date}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
