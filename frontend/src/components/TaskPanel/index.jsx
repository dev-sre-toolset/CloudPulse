import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { CheckSquare, X, Plus, ChevronRight, ChevronDown, Loader2, Clock, User } from 'lucide-react'
import { tasksApi } from '../../services/api'
import useStore from '../../store'
import TaskCreationModal from '../TaskCreationModal'

const STATUS_COLORS = {
  todo:        'bg-gray-800 text-gray-300',
  in_progress: 'bg-blue-900/30 text-blue-400',
  blocked:     'bg-red-900/30 text-red-400',
  done:        'bg-green-900/30 text-green-400',
  cancelled:   'bg-gray-900 text-gray-600',
}

const PRIORITY_COLORS = {
  critical: 'text-red-400',
  high:     'text-orange-400',
  medium:   'text-yellow-400',
  low:      'text-blue-400',
}

function TaskCard({ task, onStatusChange, showAssignee = false }) {
  const [expanded, setExpanded] = useState(false)
  const [noteText, setNoteText] = useState('')
  const qc = useQueryClient()

  const addNote = useMutation({
    mutationFn: (text) => tasksApi.addNote(task.task_id, text),
    onSuccess: () => { qc.invalidateQueries(['tasks']); setNoteText('') },
  })

  const NEXT_STATUS = {
    todo:        'in_progress',
    in_progress: 'done',
    blocked:     'in_progress',
    done:        null,
  }

  return (
    <div className="bg-surface rounded-lg border border-surface-border text-xs">
      <div className="p-3">
        <div className="flex items-start justify-between gap-2">
          <p className="text-white font-medium leading-snug flex-1">{task.title}</p>
          <button onClick={() => setExpanded((v) => !v)} className="text-gray-600 hover:text-gray-400 shrink-0 mt-0.5">
            {expanded ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
          </button>
        </div>
        <div className="flex items-center gap-2 mt-2 flex-wrap">
          <span className={`px-1.5 py-0.5 rounded text-xs ${STATUS_COLORS[task.status] || 'bg-gray-800 text-gray-400'}`}>
            {task.status?.replace('_', ' ')}
          </span>
          <span className={`text-xs font-medium ${PRIORITY_COLORS[task.priority]}`}>
            {task.priority}
          </span>
          {task.due_date && (
            <span className="text-gray-500 flex items-center gap-1">
              <Clock className="w-3 h-3" />
              {new Date(task.due_date).toLocaleDateString()}
            </span>
          )}
          {showAssignee && task.assigned_to && (
            <span className="text-gray-500 flex items-center gap-1">
              <User className="w-3 h-3" />
              {task.assigned_to.full_name}
            </span>
          )}
        </div>
      </div>

      {expanded && (
        <div className="border-t border-surface-border p-3 space-y-3">
          {task.description && (
            <p className="text-gray-400 leading-relaxed">{task.description}</p>
          )}

          {/* Status updater */}
          {NEXT_STATUS[task.status] && (
            <button
              onClick={() => onStatusChange?.(task.task_id, NEXT_STATUS[task.status])}
              className="text-xs bg-brand/10 hover:bg-brand/20 text-brand-light border border-brand/20 px-3 py-1.5 rounded-lg transition-colors"
            >
              Mark as {NEXT_STATUS[task.status]?.replace('_', ' ')} →
            </button>
          )}

          {/* Notes */}
          {(task.notes || []).length > 0 && (
            <div className="space-y-1.5">
              <p className="text-gray-500 font-medium">Notes</p>
              {task.notes.map((n, i) => (
                <div key={i} className="bg-surface-hover rounded p-2 border border-surface-border">
                  <div className="flex items-center justify-between mb-0.5">
                    <span className="text-brand-light">{n.user}</span>
                    <span className="text-gray-600">{new Date(n.ts).toLocaleString()}</span>
                  </div>
                  <p className="text-gray-300">{n.text}</p>
                </div>
              ))}
            </div>
          )}

          {/* Add note */}
          <div className="flex gap-2">
            <input
              type="text"
              value={noteText}
              onChange={(e) => setNoteText(e.target.value)}
              placeholder="Add a note…"
              onKeyDown={(e) => e.key === 'Enter' && noteText.trim() && addNote.mutate(noteText.trim())}
              className="flex-1 bg-surface border border-surface-border rounded px-2 py-1 text-xs text-white placeholder-gray-600 focus:outline-none focus:border-brand"
            />
            <button
              onClick={() => noteText.trim() && addNote.mutate(noteText.trim())}
              disabled={addNote.isPending || !noteText.trim()}
              className="bg-brand hover:bg-brand-dark disabled:opacity-40 text-white px-2 py-1 rounded text-xs"
            >
              Add
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

export default function TaskPanel() {
  const [open, setOpen]             = useState(false)
  const [showCreate, setShowCreate] = useState(false)
  const user    = useStore((s) => s.user)
  const role    = user?.role || 'devops'
  const qc      = useQueryClient()

  const { data, isLoading } = useQuery({
    queryKey: ['tasks', role],
    queryFn:  () => tasksApi.list(role === 'devops' ? {} : { all: '1' }).then((r) => r.data.tasks),
    enabled:  open,
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, status }) => tasksApi.update(id, { status }),
    onSuccess: () => qc.invalidateQueries(['tasks']),
  })

  const tasks = data || []

  // For Tech Lead: group by status
  const grouped = role === 'techlead' ? {
    todo:        tasks.filter((t) => t.status === 'todo'),
    in_progress: tasks.filter((t) => t.status === 'in_progress'),
    blocked:     tasks.filter((t) => t.status === 'blocked'),
    done:        tasks.filter((t) => t.status === 'done'),
  } : null

  // Executive summary
  const execStats = role === 'executive' ? {
    total:    tasks.length,
    done:     tasks.filter((t) => t.status === 'done').length,
    overdue:  tasks.filter((t) => t.due_date && new Date(t.due_date) < new Date() && t.status !== 'done').length,
  } : null

  return (
    <>
      {showCreate && (
        <TaskCreationModal onClose={() => setShowCreate(false)} onCreated={() => qc.invalidateQueries(['tasks'])} />
      )}

      {/* Toggle button */}
      <button
        onClick={() => setOpen((v) => !v)}
        className="fixed bottom-20 right-4 z-30 flex items-center gap-2 bg-surface-card border border-surface-border hover:border-brand/50 text-white text-xs font-medium px-3 py-2 rounded-full shadow-lg transition-colors"
        title="Task Panel"
      >
        <CheckSquare className="w-4 h-4 text-brand-light" />
        {tasks.filter((t) => t.status !== 'done' && t.status !== 'cancelled').length > 0 && (
          <span className="bg-brand text-white text-xs w-4 h-4 rounded-full flex items-center justify-center font-bold">
            {tasks.filter((t) => t.status !== 'done' && t.status !== 'cancelled').length}
          </span>
        )}
      </button>

      {/* Panel */}
      {open && (
        <div className="fixed bottom-0 right-0 top-0 z-30 flex flex-col w-80 bg-surface-card border-l border-surface-border shadow-2xl">
          <div className="flex items-center justify-between px-4 py-3 border-b border-surface-border shrink-0">
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              <CheckSquare className="w-4 h-4 text-brand-light" />
              {role === 'devops' ? 'My Tasks' : role === 'executive' ? 'Task Overview' : 'Task Board'}
            </h2>
            <div className="flex items-center gap-2">
              {role !== 'devops' && role !== 'executive' && (
                <button
                  onClick={() => setShowCreate(true)}
                  className="text-gray-500 hover:text-brand-light transition-colors"
                  title="Create task"
                >
                  <Plus className="w-4 h-4" />
                </button>
              )}
              <button onClick={() => setOpen(false)} className="text-gray-500 hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>

          <div className="flex-1 overflow-y-auto p-3 space-y-3">
            {isLoading && (
              <div className="flex items-center justify-center py-8">
                <Loader2 className="w-5 h-5 animate-spin text-brand-light" />
              </div>
            )}

            {/* Executive view */}
            {role === 'executive' && execStats && (
              <div className="space-y-3">
                <div className="grid grid-cols-3 gap-2">
                  {[
                    { label: 'Total', value: execStats.total, color: 'text-white' },
                    { label: 'Done', value: execStats.done, color: 'text-green-400' },
                    { label: 'Overdue', value: execStats.overdue, color: 'text-red-400' },
                  ].map(({ label, value, color }) => (
                    <div key={label} className="bg-surface rounded-lg p-3 border border-surface-border text-center">
                      <p className={`text-lg font-bold ${color}`}>{value}</p>
                      <p className="text-xs text-gray-500">{label}</p>
                    </div>
                  ))}
                </div>
                {execStats.total > 0 && (
                  <div>
                    <div className="flex items-center justify-between text-xs text-gray-400 mb-1.5">
                      <span>Completion</span>
                      <span>{Math.round(execStats.done / execStats.total * 100)}%</span>
                    </div>
                    <div className="h-2 bg-surface rounded-full overflow-hidden">
                      <div className="h-full bg-green-500 rounded-full transition-all"
                        style={{ width: `${execStats.done / execStats.total * 100}%` }} />
                    </div>
                  </div>
                )}
                {tasks.slice(0, 5).map((t) => (
                  <div key={t.task_id} className="flex items-center gap-2 text-xs">
                    <span className={`w-2 h-2 rounded-full shrink-0 ${
                      t.status === 'done' ? 'bg-green-400' :
                      t.status === 'blocked' ? 'bg-red-400' : 'bg-brand'
                    }`} />
                    <span className="text-gray-300 truncate flex-1">{t.title}</span>
                    <span className="text-gray-600 shrink-0">{t.assigned_to?.full_name?.split(' ')[0]}</span>
                  </div>
                ))}
              </div>
            )}

            {/* DevOps view — my tasks */}
            {role === 'devops' && !isLoading && (
              <div className="space-y-2">
                {tasks.length === 0 && (
                  <div className="text-center py-8">
                    <CheckSquare className="w-8 h-8 text-gray-600 mx-auto mb-2" />
                    <p className="text-sm text-gray-500">No tasks assigned to you</p>
                  </div>
                )}
                {tasks.map((t) => (
                  <TaskCard key={t.task_id} task={t}
                    onStatusChange={(id, status) => updateMutation.mutate({ id, status })} />
                ))}
              </div>
            )}

            {/* Tech Lead view — grouped Kanban */}
            {role === 'techlead' && grouped && !isLoading && (
              <div className="space-y-4">
                <button
                  onClick={() => setShowCreate(true)}
                  className="w-full flex items-center justify-center gap-2 border border-dashed border-brand/30 rounded-lg py-2 text-xs text-brand-light hover:bg-brand/5 transition-colors"
                >
                  <Plus className="w-3.5 h-3.5" /> New Task
                </button>
                {[
                  { key: 'todo',        label: 'To Do',       color: 'text-gray-400' },
                  { key: 'in_progress', label: 'In Progress',  color: 'text-blue-400' },
                  { key: 'blocked',     label: 'Blocked',      color: 'text-red-400' },
                  { key: 'done',        label: 'Done',         color: 'text-green-400' },
                ].map(({ key, label, color }) => (
                  <div key={key}>
                    <div className="flex items-center justify-between mb-1.5">
                      <span className={`text-xs font-semibold ${color}`}>{label}</span>
                      <span className="text-xs text-gray-600 bg-surface px-1.5 py-0.5 rounded">
                        {grouped[key]?.length || 0}
                      </span>
                    </div>
                    <div className="space-y-1.5">
                      {(grouped[key] || []).map((t) => (
                        <TaskCard key={t.task_id} task={t} showAssignee
                          onStatusChange={(id, status) => updateMutation.mutate({ id, status })} />
                      ))}
                      {(grouped[key] || []).length === 0 && (
                        <p className="text-xs text-gray-700 text-center py-2">Empty</p>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </>
  )
}
