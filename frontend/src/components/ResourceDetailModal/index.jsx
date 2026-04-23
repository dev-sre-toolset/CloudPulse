import { useState, useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  X, Server, BarChart2, Shield, Lightbulb, CheckSquare,
  ChevronRight, AlertTriangle, Check, Loader2, Plus
} from 'lucide-react'
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer
} from 'recharts'
import { resourcesApi } from '../../services/api'

const TABS = [
  { id: 'overview',        label: 'Overview',        icon: Server },
  { id: 'metrics',         label: 'Metrics',          icon: BarChart2 },
  { id: 'compliance',      label: 'Compliance',       icon: Shield },
  { id: 'recommendations', label: 'Recommendations',  icon: Lightbulb },
  { id: 'tasks',           label: 'Tasks',             icon: CheckSquare },
]

const SEV_COLORS = {
  critical: 'text-red-400 bg-red-900/20 border-red-800/40',
  high:     'text-orange-400 bg-orange-900/20 border-orange-800/40',
  medium:   'text-yellow-400 bg-yellow-900/20 border-yellow-800/40',
  low:      'text-blue-400 bg-blue-900/20 border-blue-800/40',
  info:     'text-gray-400 bg-gray-900/20 border-gray-700',
}

const STATUS_CHECK = {
  PASS: 'text-green-400',
  FAIL: 'text-red-400',
  WARN: 'text-yellow-400',
}

function MetadataGrid({ data }) {
  if (!data || typeof data !== 'object') return null
  const entries = Object.entries(data).slice(0, 24)
  return (
    <div className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
      {entries.map(([k, v]) => (
        <div key={k} className="flex flex-col">
          <span className="text-gray-500 font-mono">{k}</span>
          <span className="text-white truncate" title={String(v)}>
            {typeof v === 'object' ? JSON.stringify(v) : String(v ?? '—')}
          </span>
        </div>
      ))}
    </div>
  )
}

function MetricChart({ series, metricKey, label, color }) {
  const data = (series || []).filter((p) => p[metricKey] != null)
  if (!data.length) return <p className="text-xs text-gray-600 text-center py-4">No data</p>
  return (
    <div className="mb-4">
      <p className="text-xs text-gray-400 mb-2">{label}</p>
      <ResponsiveContainer width="100%" height={100}>
        <LineChart data={data}>
          <CartesianGrid strokeDasharray="3 3" stroke="#2a2d3a" />
          <XAxis dataKey="timestamp" stroke="#4b5563" tick={{ fontSize: 9 }} hide />
          <YAxis stroke="#4b5563" tick={{ fontSize: 9 }} domain={[0, 100]} tickFormatter={(v) => `${v}%`} width={30} />
          <Tooltip
            contentStyle={{ background: '#1a1d27', border: '1px solid #2a2d3a', fontSize: 11 }}
            formatter={(v) => [`${v}%`, label]}
          />
          <Line type="monotone" dataKey={metricKey} stroke={color} strokeWidth={1.5} dot={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

export default function ResourceDetailModal({ resourceId, initialTab = 'overview', onClose, onCreateTask }) {
  const [activeTab, setActiveTab] = useState(initialTab)
  const [period, setPeriod]       = useState('24h')

  useEffect(() => { setActiveTab(initialTab) }, [initialTab])

  const { data: resData, isLoading: resLoading } = useQuery({
    queryKey: ['resource', resourceId],
    queryFn:  () => resourcesApi.get(resourceId).then((r) => r.data.resource),
    enabled:  !!resourceId,
  })

  const { data: metricsData, isLoading: metricsLoading } = useQuery({
    queryKey: ['resource-metrics', resourceId, period],
    queryFn:  () => resourcesApi.getMetrics(resourceId, period).then((r) => r.data),
    enabled:  !!resourceId && activeTab === 'metrics',
  })

  const { data: checksData, isLoading: checksLoading } = useQuery({
    queryKey: ['resource-checks', resourceId],
    queryFn:  () => resourcesApi.getChecks(resourceId).then((r) => r.data.checks),
    enabled:  !!resourceId && activeTab === 'compliance',
  })

  const { data: recsData, isLoading: recsLoading } = useQuery({
    queryKey: ['resource-recs', resourceId],
    queryFn:  () => resourcesApi.getRecommendations(resourceId).then((r) => r.data.recommendations),
    enabled:  !!resourceId && activeTab === 'recommendations',
  })

  const { data: tasksData, isLoading: tasksLoading } = useQuery({
    queryKey: ['resource-tasks', resourceId],
    queryFn:  () => resourcesApi.getTasks(resourceId).then((r) => r.data.tasks),
    enabled:  !!resourceId && activeTab === 'tasks',
  })

  if (!resourceId) return null

  const resource = resData

  return (
    <div className="fixed inset-0 z-40 flex">
      {/* Backdrop */}
      <div className="flex-1 bg-black/50" onClick={onClose} />

      {/* Panel */}
      <div className="w-full max-w-xl bg-surface border-l border-surface-border flex flex-col h-full shadow-2xl animate-slide-in-right overflow-hidden">
        {/* Header */}
        <div className="flex items-start justify-between px-5 py-4 border-b border-surface-border shrink-0">
          <div className="min-w-0 flex-1">
            {resLoading ? (
              <div className="h-4 w-32 bg-surface-border rounded animate-pulse" />
            ) : (
              <>
                <p className="text-xs text-gray-500 font-mono">{resource?.resource_type}</p>
                <h2 className="text-base font-semibold text-white truncate">{resource?.resource_name}</h2>
                <p className="text-xs text-gray-400">{resource?.region} · {resource?.status}</p>
              </>
            )}
          </div>
          <button onClick={onClose} className="text-gray-500 hover:text-white ml-4 shrink-0">
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Tabs */}
        <div className="flex border-b border-surface-border shrink-0 overflow-x-auto">
          {TABS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              onClick={() => setActiveTab(id)}
              className={`flex items-center gap-1.5 px-4 py-3 text-xs font-medium whitespace-nowrap transition-colors border-b-2 ${
                activeTab === id
                  ? 'border-brand text-brand-light'
                  : 'border-transparent text-gray-500 hover:text-white'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {label}
            </button>
          ))}
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto p-5 space-y-4">

          {/* OVERVIEW */}
          {activeTab === 'overview' && (
            resLoading ? <div className="text-gray-500 text-sm">Loading…</div> : (
              <>
                <div className="grid grid-cols-2 gap-3 text-xs">
                  {[
                    ['Type',   resource?.resource_type],
                    ['Region', resource?.region],
                    ['Status', resource?.status],
                    ['Last sync', resource?.last_ingest_ts ? new Date(resource.last_ingest_ts).toLocaleString() : '—'],
                  ].map(([k, v]) => (
                    <div key={k} className="bg-surface-hover rounded-lg p-3 border border-surface-border">
                      <p className="text-gray-500 mb-0.5">{k}</p>
                      <p className="text-white font-medium">{v || '—'}</p>
                    </div>
                  ))}
                </div>

                {resource?.tags && Object.keys(resource.tags).length > 0 && (
                  <div>
                    <p className="text-xs font-semibold text-white mb-2">Tags</p>
                    <div className="flex flex-wrap gap-1.5">
                      {Object.entries(resource.tags).map(([k, v]) => (
                        <span key={k} className="text-xs bg-brand/10 text-brand-light border border-brand/20 px-2 py-0.5 rounded-full">
                          {k}: {v}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {resource?.metadata && Object.keys(resource.metadata).length > 0 && (
                  <div>
                    <p className="text-xs font-semibold text-white mb-2">Configuration</p>
                    <div className="bg-surface-hover rounded-lg p-3 border border-surface-border">
                      <MetadataGrid data={resource.metadata} />
                    </div>
                  </div>
                )}
              </>
            )
          )}

          {/* METRICS */}
          {activeTab === 'metrics' && (
            <>
              <div className="flex gap-2 mb-2">
                {['24h', '7d', '30d'].map((p) => (
                  <button key={p} onClick={() => setPeriod(p)}
                    className={`text-xs px-3 py-1.5 rounded-lg transition-colors ${
                      period === p ? 'bg-brand text-white' : 'bg-surface-hover text-gray-400 hover:text-white border border-surface-border'
                    }`}>
                    {p}
                  </button>
                ))}
              </div>
              {metricsLoading ? (
                <div className="flex items-center justify-center py-8">
                  <Loader2 className="w-5 h-5 animate-spin text-brand-light" />
                </div>
              ) : (
                <>
                  <MetricChart series={metricsData?.series} metricKey="cpu_utilization" label="CPU Utilization %" color="#6366f1" />
                  <MetricChart series={metricsData?.series} metricKey="memory_utilization" label="Memory Utilization %" color="#22c55e" />
                  <MetricChart series={metricsData?.series} metricKey="gpu_utilization" label="GPU Utilization %" color="#f59e0b" />
                </>
              )}
            </>
          )}

          {/* COMPLIANCE */}
          {activeTab === 'compliance' && (
            checksLoading ? <div className="text-gray-500 text-sm">Loading…</div> : (
              <div className="space-y-2">
                {(checksData || []).length === 0 && (
                  <div className="text-center py-8">
                    <Check className="w-8 h-8 text-green-400 mx-auto mb-2" />
                    <p className="text-sm text-green-400">No compliance findings</p>
                  </div>
                )}
                {(checksData || []).map((c) => (
                  <div key={c.check_id} className={`rounded-lg p-3 border text-xs ${SEV_COLORS[c.severity] || SEV_COLORS.info}`}>
                    <div className="flex items-center justify-between mb-1">
                      <span className={`font-mono font-medium ${STATUS_CHECK[c.status]}`}>
                        {c.status === 'PASS' ? '✓' : '✗'} {c.check_id_external}
                      </span>
                      <span className="text-gray-500">{c.check_standard}</span>
                    </div>
                    <p className="text-white font-medium">{c.check_title}</p>
                    {c.finding_details && (
                      <p className="text-gray-400 mt-1 line-clamp-3">{c.finding_details}</p>
                    )}
                    {c.remediation_link && (
                      <a href={c.remediation_link} target="_blank" rel="noopener noreferrer"
                        className="text-brand-light hover:underline mt-1 inline-block">
                        Remediation guide →
                      </a>
                    )}
                  </div>
                ))}
              </div>
            )
          )}

          {/* RECOMMENDATIONS */}
          {activeTab === 'recommendations' && (
            recsLoading ? <div className="text-gray-500 text-sm">Loading…</div> : (
              <div className="space-y-2">
                {(recsData || []).length === 0 && (
                  <p className="text-sm text-gray-500 text-center py-8">No recommendations for this resource</p>
                )}
                {(recsData || []).map((r) => (
                  <div key={r.rec_id} className="bg-surface-hover rounded-lg p-3 border border-surface-border">
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-xs text-white font-medium">{r.title}</p>
                      <span className={`shrink-0 text-xs px-1.5 py-0.5 rounded border ${SEV_COLORS[r.severity] || SEV_COLORS.info}`}>
                        {r.severity}
                      </span>
                    </div>
                    <div className="flex items-center justify-between mt-2">
                      <span className="text-xs text-gray-500 font-mono">{r.agent_source} · {r.status}</span>
                      {r.potential_savings > 0 && (
                        <span className="text-xs text-green-400">${r.potential_savings.toLocaleString()}/yr</span>
                      )}
                    </div>
                    {onCreateTask && (
                      <button
                        onClick={() => onCreateTask({ resource_id: resourceId, recommendation_id: r.rec_id, rec_title: r.title })}
                        className="mt-2 text-xs text-brand-light hover:underline flex items-center gap-1"
                      >
                        <Plus className="w-3 h-3" /> Convert to Task
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )
          )}

          {/* TASKS */}
          {activeTab === 'tasks' && (
            tasksLoading ? <div className="text-gray-500 text-sm">Loading…</div> : (
              <>
                {onCreateTask && (
                  <button
                    onClick={() => onCreateTask({ resource_id: resourceId })}
                    className="w-full flex items-center justify-center gap-2 border border-dashed border-brand/40 rounded-lg py-2 text-xs text-brand-light hover:bg-brand/5 transition-colors"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    Create Task for this Resource
                  </button>
                )}
                <div className="space-y-2">
                  {(tasksData || []).length === 0 && (
                    <p className="text-sm text-gray-500 text-center py-6">No tasks linked to this resource</p>
                  )}
                  {(tasksData || []).map((t) => (
                    <div key={t.task_id} className="bg-surface-hover rounded-lg p-3 border border-surface-border">
                      <div className="flex items-center justify-between">
                        <p className="text-xs text-white font-medium">{t.title}</p>
                        <span className={`text-xs px-1.5 py-0.5 rounded ${
                          t.status === 'done' ? 'bg-green-900/20 text-green-400' :
                          t.status === 'in_progress' ? 'bg-blue-900/20 text-blue-400' :
                          t.status === 'blocked' ? 'bg-red-900/20 text-red-400' :
                          'bg-surface text-gray-400'
                        }`}>
                          {t.status}
                        </span>
                      </div>
                      {t.assigned_to && (
                        <p className="text-xs text-gray-500 mt-1">Assigned: {t.assigned_to.full_name}</p>
                      )}
                    </div>
                  ))}
                </div>
              </>
            )
          )}
        </div>
      </div>
    </div>
  )
}
