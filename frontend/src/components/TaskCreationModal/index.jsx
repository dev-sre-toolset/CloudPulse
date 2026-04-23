import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { X, Loader2, Calendar, User } from 'lucide-react'
import { tasksApi } from '../../services/api'

export default function TaskCreationModal({ onClose, prefill = {}, onCreated }) {
  const qc = useQueryClient()
  const [form, setForm] = useState({
    title:                     prefill.rec_title || '',
    description:               '',
    priority:                  'medium',
    assigned_to:               null,
    due_date:                  '',
    related_resource_id:       prefill.resource_id || null,
    related_recommendation_id: prefill.recommendation_id || null,
  })
  const [error, setError] = useState(null)

  const { data: usersData } = useQuery({
    queryKey: ['org-users'],
    queryFn:  () => tasksApi.orgUsers().then((r) => r.data.users),
  })

  const createMutation = useMutation({
    mutationFn: (data) => tasksApi.create(data),
    onSuccess: (res) => {
      qc.invalidateQueries(['tasks'])
      qc.invalidateQueries(['resource-tasks', form.related_resource_id])
      onCreated?.(res.data.task)
      onClose?.()
    },
    onError: (err) => setError(err.response?.data?.error || 'Failed to create task'),
  })

  const devopsUsers = (usersData || []).filter((u) => u.role === 'devops')

  const handleSubmit = (e) => {
    e.preventDefault()
    if (!form.title.trim()) { setError('Title is required'); return }
    createMutation.mutate({
      ...form,
      due_date: form.due_date || null,
    })
  }

  const PRIORITIES = [
    { value: 'critical', label: 'Critical', color: 'text-red-400' },
    { value: 'high',     label: 'High',     color: 'text-orange-400' },
    { value: 'medium',   label: 'Medium',   color: 'text-yellow-400' },
    { value: 'low',      label: 'Low',      color: 'text-blue-400' },
  ]

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
      <div className="bg-surface-card border border-surface-border rounded-2xl p-6 w-full max-w-lg mx-4 max-h-[90vh] overflow-y-auto">
        <div className="flex items-center justify-between mb-5">
          <h2 className="text-sm font-semibold text-white">Create Task</h2>
          <button onClick={onClose} className="text-gray-500 hover:text-white"><X className="w-4 h-4" /></button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          {/* Title */}
          <div>
            <label className="block text-xs text-gray-400 mb-1.5">Title *</label>
            <input
              type="text"
              value={form.title}
              onChange={(e) => setForm((p) => ({ ...p, title: e.target.value }))}
              placeholder="Describe the task…"
              className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand"
              autoFocus
            />
          </div>

          {/* Description */}
          <div>
            <label className="block text-xs text-gray-400 mb-1.5">Description</label>
            <textarea
              value={form.description}
              onChange={(e) => setForm((p) => ({ ...p, description: e.target.value }))}
              placeholder="Add details, acceptance criteria, steps…"
              rows={3}
              className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand resize-none"
            />
          </div>

          {/* Priority + Due date */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-gray-400 mb-1.5">Priority</label>
              <select value={form.priority} onChange={(e) => setForm((p) => ({ ...p, priority: e.target.value }))}
                className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white focus:outline-none focus:border-brand">
                {PRIORITIES.map((p) => (
                  <option key={p.value} value={p.value}>{p.label}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1.5 flex items-center gap-1">
                <Calendar className="w-3 h-3" /> Due Date
              </label>
              <input type="date" value={form.due_date}
                onChange={(e) => setForm((p) => ({ ...p, due_date: e.target.value }))}
                className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white focus:outline-none focus:border-brand" />
            </div>
          </div>

          {/* Assign to */}
          <div>
            <label className="block text-xs text-gray-400 mb-1.5 flex items-center gap-1">
              <User className="w-3 h-3" /> Assign to DevOps Engineer
            </label>
            <select value={form.assigned_to || ''}
              onChange={(e) => setForm((p) => ({ ...p, assigned_to: e.target.value || null }))}
              className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white focus:outline-none focus:border-brand">
              <option value="">Unassigned</option>
              {devopsUsers.map((u) => (
                <option key={u.user_id} value={u.user_id}>{u.full_name} ({u.email})</option>
              ))}
            </select>
          </div>

          {/* Context links */}
          {(form.related_resource_id || form.related_recommendation_id) && (
            <div className="bg-surface-hover rounded-lg px-3 py-2 border border-surface-border text-xs space-y-1">
              <p className="text-gray-400 font-medium">Linked context</p>
              {form.related_resource_id && (
                <p className="text-gray-500">Resource: <span className="font-mono text-brand-light">{form.related_resource_id.slice(0,8)}…</span></p>
              )}
              {form.related_recommendation_id && (
                <p className="text-gray-500">Recommendation: <span className="font-mono text-brand-light">{form.related_recommendation_id.slice(0,8)}…</span></p>
              )}
            </div>
          )}

          {error && (
            <p className="text-xs text-red-400 bg-red-900/20 border border-red-800/40 rounded-lg px-3 py-2">{error}</p>
          )}

          <div className="flex gap-3 pt-2">
            <button type="button" onClick={onClose}
              className="flex-1 border border-surface-border text-gray-400 hover:text-white text-sm py-2.5 rounded-xl transition-colors">
              Cancel
            </button>
            <button type="submit" disabled={createMutation.isPending}
              className="flex-1 bg-brand hover:bg-brand-dark disabled:opacity-40 text-white text-sm font-medium py-2.5 rounded-xl transition-colors flex items-center justify-center gap-2">
              {createMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : null}
              {createMutation.isPending ? 'Creating…' : 'Create Task'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
