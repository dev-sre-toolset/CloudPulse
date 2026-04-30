import { useState, useRef } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import {
  ScatterChart, Scatter, XAxis, YAxis, ZAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, BarChart, Bar, LineChart, Line, Legend, Cell,
} from 'recharts'
import { Server, Zap, HardDrive, CheckCircle2, ChevronDown, ChevronUp, CheckSquare, Plus } from 'lucide-react'
import { devopsApi, recsApi, tasksApi, servicesApi } from '../../services/api'
import MetricCard from '../../components/common/MetricCard'
import LoadingSpinner from '../../components/common/LoadingSpinner'
import SeverityBadge from '../../components/common/SeverityBadge'
import ResourceDetailModal from '../../components/ResourceDetailModal'
import TaskCreationModal from '../../components/TaskCreationModal'

const fmt = (n) => n >= 1000 ? `$${(n / 1000).toFixed(0)}K` : `$${(n || 0).toFixed(0)}`

const LABEL_COLORS = {
  'underutilized':       '#ef4444',
  'oversized-candidate': '#f59e0b',
  'right-sized':         '#22c55e',
  'over-utilized':       '#a855f7',
}

const STATUS_COLORS = {
  todo:        'bg-gray-800 text-gray-300',
  in_progress: 'bg-blue-900/30 text-blue-400',
  blocked:     'bg-red-900/30 text-red-400',
  done:        'bg-green-900/30 text-green-400',
}

function ClickableScatterDot(props) {
  const { cx, cy, payload, onClick } = props
  const color = LABEL_COLORS[payload?.label] || '#6366f1'
  return (
    <circle
      cx={cx} cy={cy} r={5}
      fill={color} fillOpacity={0.8}
      stroke={color} strokeWidth={1}
      style={{ cursor: payload?.resource_id ? 'pointer' : 'default' }}
      onClick={() => payload?.resource_id && onClick?.(payload.resource_id)}
    />
  )
}

function RecRow({ rec, onConvertToTask }) {
  const [open, setOpen] = useState(false)
  const qc = useQueryClient()
  const mut = useMutation({
    mutationFn: ({ id, s }) => recsApi.updateStatus(id, s),
    onSuccess: () => qc.invalidateQueries(['devops']),
  })

  return (
    <div className="border border-surface-border rounded-lg overflow-hidden">
      <button
        className="w-full flex items-start gap-3 p-3 hover:bg-surface-hover transition-colors text-left"
        onClick={() => setOpen((o) => !o)}
      >
        <SeverityBadge value={rec.severity} className="shrink-0 mt-0.5" />
        <div className="flex-1 min-w-0">
          <p className="text-xs text-white font-medium line-clamp-1">{rec.title}</p>
          <div className="flex items-center gap-3 mt-1">
            <span className="text-xs text-gray-600">{rec.agent}</span>
            {rec.potential_savings > 0 && (
              <span className="text-xs text-success font-mono">{fmt(rec.potential_savings)}/yr</span>
            )}
          </div>
        </div>
        {open ? <ChevronUp className="w-4 h-4 text-gray-500 shrink-0" /> : <ChevronDown className="w-4 h-4 text-gray-500 shrink-0" />}
      </button>
      {open && (
        <div className="px-4 pb-3 bg-surface-hover border-t border-surface-border">
          <p className="text-xs text-gray-400 mt-2 mb-3 leading-relaxed">
            {(rec.description || '').replace(/\*\*/g, '')}
          </p>
          {rec.steps?.length > 0 && (
            <div className="mb-3">
              <p className="text-xs text-gray-500 mb-1">Remediation Steps:</p>
              <ol className="space-y-1">
                {rec.steps.map((s, i) => (
                  <li key={i} className="text-xs text-gray-300 flex gap-2">
                    <span className="text-brand-light shrink-0">{i + 1}.</span>
                    <span className="font-mono text-xs">{s}</span>
                  </li>
                ))}
              </ol>
            </div>
          )}
          <div className="flex gap-2 mt-2 flex-wrap">
            {['deferred', 'implemented', 'dismissed'].map((s) => (
              <button key={s} onClick={() => mut.mutate({ id: rec.rec_id, s })}
                className="text-xs px-2.5 py-1 rounded bg-surface border border-surface-border hover:bg-surface-hover text-gray-400 hover:text-white transition-colors capitalize">
                {s}
              </button>
            ))}
            <button
              onClick={() => onConvertToTask?.({ recommendation_id: rec.rec_id, rec_title: rec.title, resource_id: rec.resource_id })}
              className="text-xs px-2.5 py-1 rounded bg-brand/10 border border-brand/20 text-brand-light hover:bg-brand/20 transition-colors flex items-center gap-1"
            >
              <Plus className="w-3 h-3" /> Create Task
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

function MyTasksWidget() {
  const qc = useQueryClient()
  const { data, isLoading } = useQuery({
    queryKey: ['my-tasks'],
    queryFn:  () => tasksApi.list().then((r) => r.data.tasks),
  })
  const updateMutation = useMutation({
    mutationFn: ({ id, status }) => tasksApi.update(id, { status }),
    onSuccess: () => qc.invalidateQueries(['my-tasks']),
  })

  const tasks = (data || []).filter((t) => t.status !== 'done' && t.status !== 'cancelled')

  if (!isLoading && tasks.length === 0) return null

  return (
    <div className="bg-surface-card border border-surface-border rounded-xl p-5">
      <h2 className="text-sm font-semibold text-white mb-3 flex items-center gap-2">
        <CheckSquare className="w-4 h-4 text-brand-light" />
        My Tasks ({tasks.length})
      </h2>
      {isLoading ? (
        <p className="text-gray-500 text-xs">Loading tasks…</p>
      ) : (
        <div className="space-y-2">
          {tasks.slice(0, 5).map((t) => (
            <div key={t.task_id} className="flex items-center gap-3 p-2 bg-surface-hover rounded-lg border border-surface-border">
              <span className={`text-xs px-1.5 py-0.5 rounded shrink-0 ${STATUS_COLORS[t.status] || 'bg-gray-800 text-gray-400'}`}>
                {t.status?.replace('_', ' ')}
              </span>
              <span className="text-xs text-white flex-1 truncate">{t.title}</span>
              {t.due_date && (
                <span className={`text-xs shrink-0 ${new Date(t.due_date) < new Date() ? 'text-red-400' : 'text-gray-500'}`}>
                  {new Date(t.due_date).toLocaleDateString()}
                </span>
              )}
              {t.status !== 'done' && (
                <button
                  onClick={() => updateMutation.mutate({ id: t.task_id, status: t.status === 'todo' ? 'in_progress' : 'done' })}
                  className="text-xs text-brand-light hover:underline shrink-0"
                >
                  {t.status === 'todo' ? 'Start' : 'Done'}
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export default function DevOpsDashboard() {
  const [regionFilter, setRegionFilter] = useState('')
  const [selectedResource, setSelectedResource] = useState(null)
  const [createTask, setCreateTask]             = useState(null)
  const scatterRef = useRef(null)
  const navigate   = useNavigate()

  const { data, isLoading, error } = useQuery({
    queryKey: ['devops', regionFilter],
    queryFn:  () => devopsApi.getDashboard(regionFilter ? { region: regionFilter } : {}).then((r) => r.data),
  })

  const { data: svcData } = useQuery({
    queryKey: ['devops-services-kpis'],
    queryFn:  () => servicesApi.all().then((r) => r.data),
  })

  if (isLoading) return <LoadingSpinner text="Loading DevOps data…" />
  if (error)     return <div className="text-red-400 p-4">Error: {error.message}</div>

  const { resource_utilization_data, storage_cost_reduction, spot_instance_savings,
          actionable_recommendations, security_configuration_fixes,
          available_regions, summary } = data

  const scrollToScatter = () => scatterRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })

  return (
    <div className="space-y-6">
      {selectedResource && (
        <ResourceDetailModal
          resourceId={selectedResource.id}
          initialTab={selectedResource.tab || 'overview'}
          onClose={() => setSelectedResource(null)}
          onCreateTask={(prefill) => { setSelectedResource(null); setCreateTask(prefill) }}
        />
      )}
      {createTask && (
        <TaskCreationModal prefill={createTask} onClose={() => setCreateTask(null)} />
      )}

      {/* KPI Row */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          title="Total Instances" icon={Server} value={summary?.total_instances ?? '—'} color="info"
          action={{ label: 'View utilisation scatter', onClick: scrollToScatter }}
        />
        <MetricCard
          title="Underutilized" icon={Zap} value={summary?.underutilized ?? 0} color="danger" sub="Low CPU + Memory"
          action={{ label: 'View shutdown candidates', onClick: () => navigate('/devops/optimise?action=shutdown') }}
        />
        <MetricCard
          title="Oversized" icon={Server} value={summary?.oversized_candidates ?? 0} color="warning" sub="Right-size candidates"
          action={{ label: 'View right-size candidates', onClick: () => navigate('/devops/optimise?action=rightsize') }}
        />
        <MetricCard
          title="Spot Ratio" icon={HardDrive} value={`${summary?.spot_ratio ?? 0}%`} color="success" sub="Using spot pricing"
          action={{ label: 'View spot opportunities', onClick: () => navigate('/devops/optimise?action=spot') }}
        />
      </div>

      {/* Category KPI row (Managed Services, Storage, Network) */}
      {svcData?.savings_by_category && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {['managed_scaling', 'storage_management', 'network_optimization', 'instance_optimization'].map(cat => {
            const row = (svcData.savings_by_category || []).find(c => c.category === cat) || { annual_savings: 0, count: 0 }
            const labels = {
              managed_scaling: ['Managed Services', 'scaling savings', '/devops/services'],
              storage_management: ['Storage Mgmt', 'bucket/disk savings', '/devops/storage'],
              network_optimization: ['Network', 'egress + LB savings', '/devops/network'],
              instance_optimization: ['Instance Optimise', 'compute savings', '/devops/optimise'],
            }
            const [title, sub, to] = labels[cat]
            const colors = { managed_scaling: 'brand', storage_management: 'info', network_optimization: 'warning', instance_optimization: 'success' }
            const fmtM = (n) => n >= 1_000_000 ? `$${(n/1_000_000).toFixed(1)}M` : n >= 1_000 ? `$${(n/1_000).toFixed(0)}K` : `$${(+n).toFixed(0)}`
            return (
              <MetricCard
                key={cat}
                title={title}
                icon={HardDrive}
                value={fmtM(row.annual_savings)}
                sub={`${row.count} opp · ${sub}`}
                color={colors[cat]}
                action={{ label: 'Drill in', onClick: () => navigate(to) }}
              />
            )
          })}
        </div>
      )}

      {/* My Tasks quick-view */}
      <MyTasksWidget />

      {/* Region Filter */}
      <div className="flex items-center gap-3">
        <label className="text-xs text-gray-500">Filter by Region:</label>
        <select value={regionFilter} onChange={(e) => setRegionFilter(e.target.value)}
          className="bg-surface-card border border-surface-border text-white text-xs rounded px-2 py-1 focus:outline-none focus:border-brand">
          <option value="">All Regions</option>
          {(available_regions || []).map((r) => <option key={r}>{r}</option>)}
        </select>
        <div className="flex items-center gap-3 ml-auto">
          {Object.entries(LABEL_COLORS).map(([label, color]) => (
            <div key={label} className="flex items-center gap-1">
              <div className="w-2.5 h-2.5 rounded-full" style={{ background: color }} />
              <span className="text-xs text-gray-500 capitalize">{label.replace('-', ' ')}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Scatter Plot — clickable dots */}
      <div ref={scatterRef} className="bg-surface-card border border-surface-border rounded-xl p-5">
        <h2 className="text-sm font-semibold text-white mb-1">Resource Right-Sizing Distribution</h2>
        <p className="text-xs text-gray-500 mb-4">Click any dot to view resource detail</p>
        <ResponsiveContainer width="100%" height={300}>
          <ScatterChart margin={{ top: 10, right: 20, bottom: 10, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#2a2d3a" />
            <XAxis dataKey="cpuUtil" name="CPU %" stroke="#4b5563" tick={{ fontSize: 11 }}
              label={{ value: 'CPU Utilization %', position: 'insideBottom', offset: -5, fill: '#6b7280', fontSize: 11 }} />
            <YAxis dataKey="memUtil" name="Mem %" stroke="#4b5563" tick={{ fontSize: 11 }}
              label={{ value: 'Memory %', angle: -90, position: 'insideLeft', fill: '#6b7280', fontSize: 11 }} />
            <ZAxis range={[30, 60]} />
            <Tooltip
              contentStyle={{ background: '#1a1d27', border: '1px solid #2a2d3a' }}
              content={({ active, payload }) => {
                if (!active || !payload?.[0]) return null
                const d = payload[0].payload
                return (
                  <div className="bg-surface-card border border-surface-border rounded-lg p-3 text-xs">
                    <p className="text-white font-medium mb-1">{d.name}</p>
                    <p className="text-gray-400">{d.machineType} · {d.region}</p>
                    <p>CPU: <span className="text-white">{d.cpuUtil}%</span></p>
                    <p>Mem: <span className="text-white">{d.memUtil}%</span></p>
                    <p>Cost: <span className="text-white">${d.hourlyCost}/hr</span></p>
                    {d.resource_id && <p className="text-brand-light mt-1">Click to view details →</p>}
                    <div className="mt-1">
                      <span className="px-1.5 py-0.5 rounded text-xs font-medium"
                        style={{ background: LABEL_COLORS[d.label] + '33', color: LABEL_COLORS[d.label] }}>
                        {d.label}
                      </span>
                    </div>
                  </div>
                )
              }}
            />
            <Scatter
              data={resource_utilization_data || []}
              shape={(props) => (
                <ClickableScatterDot {...props} onClick={(id) => setSelectedResource({ id, tab: 'overview' })} />
              )}
            />
          </ScatterChart>
        </ResponsiveContainer>
      </div>

      {/* Row: Storage + Spot */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-surface-card border border-surface-border rounded-xl p-5">
          <h2 className="text-sm font-semibold text-white mb-4">Storage Cost Reduction Potential</h2>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={(storage_cost_reduction || []).slice(0, 10)} layout="vertical">
              <CartesianGrid strokeDasharray="3 3" stroke="#2a2d3a" />
              <XAxis type="number" stroke="#4b5563" tick={{ fontSize: 10 }} tickFormatter={(v) => `$${v}`} />
              <YAxis type="category" dataKey="name" stroke="#4b5563" tick={{ fontSize: 9 }} width={120} />
              <Tooltip contentStyle={{ background: '#1a1d27', border: '1px solid #2a2d3a' }}
                formatter={(v, n) => [`$${v.toFixed(0)}`, n]} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar dataKey="currentMonthlyCost"   name="Current Cost"   fill="#ef4444" radius={[0, 2, 2, 0]} />
              <Bar dataKey="optimisedMonthlyCost" name="Optimised Cost" fill="#22c55e" radius={[0, 2, 2, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <div className="bg-surface-card border border-surface-border rounded-xl p-5">
          <h2 className="text-sm font-semibold text-white mb-4">Spot Instance Savings Ratio (12m)</h2>
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={(spot_instance_savings || []).slice(-12)}>
              <CartesianGrid strokeDasharray="3 3" stroke="#2a2d3a" />
              <XAxis dataKey="period" stroke="#4b5563" tick={{ fontSize: 10 }} />
              <YAxis yAxisId="l" stroke="#4b5563" tick={{ fontSize: 10 }} tickFormatter={(v) => `${v}%`} />
              <YAxis yAxisId="r" orientation="right" stroke="#4b5563" tick={{ fontSize: 10 }} tickFormatter={(v) => `$${(v/1000).toFixed(0)}K`} />
              <Tooltip contentStyle={{ background: '#1a1d27', border: '1px solid #2a2d3a' }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Line yAxisId="l" type="monotone" dataKey="spotRatio"   name="Spot %"    stroke="#6366f1" strokeWidth={2} dot={false} />
              <Line yAxisId="r" type="monotone" dataKey="spotSavings" name="Savings $" stroke="#22c55e" strokeWidth={2} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Actionable Recommendations — with Convert to Task */}
      <div className="bg-surface-card border border-surface-border rounded-xl p-5">
        <h2 className="text-sm font-semibold text-white mb-3">
          Actionable Recommendations
          <span className="ml-2 text-xs text-gray-500 font-normal">({actionable_recommendations?.length || 0} open)</span>
        </h2>
        <div className="space-y-2 max-h-96 overflow-y-auto pr-1">
          {(actionable_recommendations || []).map((rec) => (
            <RecRow key={rec.rec_id} rec={rec} onConvertToTask={setCreateTask} />
          ))}
          {(!actionable_recommendations || actionable_recommendations.length === 0) && (
            <div className="flex items-center gap-2 text-success text-sm py-4">
              <CheckCircle2 className="w-4 h-4" /> All recommendations addressed!
            </div>
          )}
        </div>
      </div>

      {/* Security Config Fixes — with Create Task */}
      {security_configuration_fixes?.length > 0 && (
        <div className="bg-surface-card border border-surface-border rounded-xl p-5">
          <h2 className="text-sm font-semibold text-white mb-3">Security Configuration Fixes</h2>
          <div className="space-y-2">
            {security_configuration_fixes.map((fix) => (
              <div key={fix.rec_id} className="flex items-start gap-3 p-3 bg-surface-hover rounded-lg">
                <SeverityBadge value={fix.severity} className="shrink-0 mt-0.5" />
                <div className="min-w-0 flex-1">
                  <p className="text-xs text-white font-medium line-clamp-1">{fix.title}</p>
                  {fix.steps?.slice(0, 2).map((s, i) => (
                    <p key={i} className="text-xs text-gray-500 font-mono mt-0.5">{i + 1}. {s}</p>
                  ))}
                </div>
                <button
                  onClick={() => setCreateTask({ rec_title: fix.title, recommendation_id: fix.rec_id })}
                  className="shrink-0 text-xs text-gray-600 hover:text-brand-light transition-colors flex items-center gap-1"
                >
                  <Plus className="w-3 h-3" /> Task
                </button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
