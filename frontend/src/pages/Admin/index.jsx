import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Users, UserPlus, Shield, Building2, Settings2, Activity, Check, X, Loader2, Clock, Save, Cloud, Trash2, Plus } from 'lucide-react'
import { usersApi, authApi, accountsApi } from '../../services/api'
import useStore from '../../store'

const ROLE_COLORS = {
  admin:     'bg-purple-500/20 text-purple-300',
  executive: 'bg-blue-500/20   text-blue-300',
  techlead:  'bg-amber-500/20  text-amber-300',
  devops:    'bg-green-500/20  text-green-300',
}
const ALL_ROLES    = ['executive', 'techlead', 'devops']
const ROLE_LABELS  = { executive: 'Executive', techlead: 'Engineering Lead', devops: 'DevOps' }

// ── Invite modal ──────────────────────────────────────────────────────────────
function InviteModal({ onClose, onInvited }) {
  const [form, setForm]     = useState({ email: '', full_name: '', role: 'devops' })
  const [loading, setLoading] = useState(false)
  const [error, setError]   = useState(null)
  const [result, setResult] = useState(null)

  const handleSubmit = async (e) => {
    e.preventDefault()
    setLoading(true); setError(null)
    try {
      const { data } = await authApi.invite(form)
      setResult(data); onInvited?.()
    } catch (err) {
      setError(err.response?.data?.error || 'Invite failed')
    } finally { setLoading(false) }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
      <div className="bg-surface-card border border-surface-border rounded-2xl p-6 w-full max-w-md mx-4">
        <div className="flex items-center justify-between mb-5">
          <h2 className="text-sm font-semibold text-white">Invite Team Member</h2>
          <button onClick={onClose} className="text-gray-500 hover:text-white"><X className="w-4 h-4" /></button>
        </div>
        {result ? (
          <div className="space-y-4">
            <div className="bg-green-900/20 border border-green-800/40 rounded-lg p-4 text-center">
              <Check className="w-8 h-8 text-green-400 mx-auto mb-2" />
              <p className="text-sm text-white font-medium">Invite created!</p>
              <p className="text-xs text-gray-400 mt-1">Share this link with {form.email}:</p>
            </div>
            <div className="bg-surface rounded-lg px-3 py-2 border border-surface-border">
              <code className="text-xs text-brand-light break-all">
                {window.location.origin}/accept-invite/{result.invite_token}
              </code>
            </div>
            <p className="text-xs text-gray-600 text-center">Token expires in 7 days</p>
            <button onClick={onClose} className="w-full bg-brand hover:bg-brand-dark text-white text-sm font-medium py-2.5 rounded-xl transition-colors">Done</button>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            {[
              { label: 'Full name',   key: 'full_name', type: 'text',  placeholder: 'Devon Ops' },
              { label: 'Work email *', key: 'email',   type: 'email', placeholder: 'devon@company.com' },
            ].map(({ label, key, type, placeholder }) => (
              <div key={key}>
                <label className="block text-xs text-gray-400 mb-1.5">{label}</label>
                <input type={type} value={form[key]} onChange={(e) => setForm((p) => ({ ...p, [key]: e.target.value }))}
                  placeholder={placeholder}
                  className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand" />
              </div>
            ))}
            <div>
              <label className="block text-xs text-gray-400 mb-1.5">Role *</label>
              <select value={form.role} onChange={(e) => setForm((p) => ({ ...p, role: e.target.value }))}
                className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white focus:outline-none focus:border-brand">
                <option value="executive">C-Level Executive</option>
                <option value="techlead">Engineering Lead</option>
                <option value="devops">DevOps Engineer</option>
                <option value="admin">Admin</option>
              </select>
            </div>
            {error && <p className="text-xs text-red-400">{error}</p>}
            <div className="flex gap-3 pt-2">
              <button type="button" onClick={onClose} className="flex-1 border border-surface-border text-gray-400 hover:text-white text-sm py-2.5 rounded-xl transition-colors">Cancel</button>
              <button type="submit" disabled={!form.email || loading}
                className="flex-1 bg-brand hover:bg-brand-dark disabled:opacity-40 text-white text-sm font-medium py-2.5 rounded-xl transition-colors flex items-center justify-center gap-2">
                {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <UserPlus className="w-4 h-4" />}
                {loading ? 'Sending…' : 'Send Invite'}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  )
}

// ── Pending approval card ─────────────────────────────────────────────────────
function PendingCard({ user }) {
  // The applicant picks a role at registration which lands in `user.roles`.
  // Pre-select it so the admin just clicks Approve unless they disagree.
  const requestedRoles = user.roles?.length ? user.roles : [user.role].filter((r) => ALL_ROLES.includes(r))
  const defaultRoles   = requestedRoles.length ? requestedRoles : ['devops']
  const [selectedRoles, setSelectedRoles] = useState(defaultRoles)
  const qc = useQueryClient()

  const approveMut = useMutation({
    mutationFn: () => usersApi.approve(user.user_id, selectedRoles),
    onSuccess:  () => { qc.invalidateQueries(['pending-users']); qc.invalidateQueries(['admin-users']) },
  })
  const rejectMut = useMutation({
    mutationFn: () => usersApi.reject(user.user_id),
    onSuccess:  () => qc.invalidateQueries(['pending-users']),
  })
  const toggle = (role) =>
    setSelectedRoles((prev) => prev.includes(role) ? prev.filter((r) => r !== role) : [...prev, role])

  const requestedLabel = requestedRoles.map((r) => ROLE_LABELS[r] || r).join(', ')

  return (
    <div className="bg-surface-card border border-amber-800/30 rounded-xl p-4 space-y-3">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-sm text-white font-medium">{user.full_name}</p>
          <p className="text-xs text-gray-500">{user.email}</p>
          <p className="text-xs text-gray-600 mt-0.5">Requested {new Date(user.created_at).toLocaleDateString()}</p>
        </div>
        <span className="text-xs bg-amber-500/10 text-amber-400 border border-amber-500/20 px-2 py-0.5 rounded-full shrink-0">Pending</span>
      </div>

      {requestedLabel && (
        <div className="bg-surface rounded-lg px-3 py-2 border border-surface-border">
          <p className="text-[11px] uppercase tracking-wide text-gray-500">Requested role</p>
          <p className="text-xs text-brand-light font-medium mt-0.5">{requestedLabel}</p>
        </div>
      )}

      <div>
        <p className="text-xs text-gray-500 mb-2">Assign roles:</p>
        <div className="flex gap-2 flex-wrap">
          {ALL_ROLES.map((role) => (
            <button key={role} onClick={() => toggle(role)}
              className={`text-xs px-2.5 py-1 rounded-lg border transition-colors ${
                selectedRoles.includes(role)
                  ? 'bg-brand/20 border-brand text-brand-light'
                  : 'bg-surface border-surface-border text-gray-500 hover:text-white'
              }`}>
              {ROLE_LABELS[role]}
            </button>
          ))}
        </div>
      </div>

      <div className="flex gap-2">
        <button onClick={() => approveMut.mutate()} disabled={approveMut.isPending || !selectedRoles.length}
          className="flex-1 flex items-center justify-center gap-1.5 bg-brand hover:bg-brand-dark disabled:opacity-40 text-white text-xs font-medium py-2 rounded-lg transition-colors">
          {approveMut.isPending ? <Loader2 className="w-3 h-3 animate-spin" /> : <Check className="w-3 h-3" />}
          Approve
        </button>
        <button onClick={() => rejectMut.mutate()} disabled={rejectMut.isPending}
          className="flex items-center justify-center gap-1 px-3 py-2 rounded-lg text-xs text-gray-400 hover:text-red-400 border border-surface-border hover:border-red-800 transition-colors">
          <X className="w-3 h-3" /> Reject
        </button>
      </div>
    </div>
  )
}

// ── Add / edit cloud account modal ──────────────────────────────────────────
function AddAccountModal({ account, onClose, onSaved }) {
  const editing = !!account
  const [form, setForm] = useState({
    display_name: account?.display_name || '',
    gcp_project_id: account?.gcp_project_id || '',
    service_account_json: '',
  })
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  const handleSubmit = async (e) => {
    e.preventDefault()
    setLoading(true); setError(null)
    let sa
    if (form.service_account_json.trim()) {
      try {
        sa = JSON.parse(form.service_account_json)
      } catch {
        setError('Service-account JSON is not valid JSON'); setLoading(false); return
      }
    }
    const payload = {
      display_name: form.display_name.trim() || undefined,
      gcp_project_id: form.gcp_project_id.trim() || undefined,
    }
    // Only send the JSON when the user pasted one (blank = keep existing on edit).
    if (sa !== undefined) payload.service_account_json = sa
    try {
      if (editing) await accountsApi.update(account.account_id, payload)
      else         await accountsApi.create(payload)
      onSaved?.(); onClose()
    } catch (err) {
      setError(err.response?.data?.error || `Failed to ${editing ? 'update' : 'add'} account`)
    } finally { setLoading(false) }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
      <div className="bg-surface-card border border-surface-border rounded-2xl p-6 w-full max-w-lg mx-4">
        <div className="flex items-center justify-between mb-5">
          <h2 className="text-sm font-semibold text-white">{editing ? 'Edit GCP Account' : 'Attach GCP Account'}</h2>
          <button onClick={onClose} className="text-gray-500 hover:text-white"><X className="w-4 h-4" /></button>
        </div>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-gray-400 mb-1.5">Display name</label>
              <input value={form.display_name} onChange={(e) => setForm((p) => ({ ...p, display_name: e.target.value }))}
                placeholder="ScaleTech Prod"
                className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand" />
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1.5">GCP Project ID</label>
              <input value={form.gcp_project_id} onChange={(e) => setForm((p) => ({ ...p, gcp_project_id: e.target.value }))}
                placeholder="scaletech-prod"
                className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand" />
            </div>
          </div>
          <div>
            <label className="block text-xs text-gray-400 mb-1.5">Service-account JSON</label>
            <textarea value={form.service_account_json}
              onChange={(e) => setForm((p) => ({ ...p, service_account_json: e.target.value }))}
              rows={7}
              placeholder={editing
                ? 'Paste new JSON to replace credentials — leave blank to keep the existing one.'
                : '{ "type": "service_account", "project_id": "...", "client_email": "...", "private_key": "..." }'}
              className="w-full font-mono bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-xs text-white placeholder-gray-600 focus:outline-none focus:border-brand resize-y" />
            <p className="text-[11px] text-gray-600 mt-1">
              {editing
                ? 'Replacing the JSON or changing the project re-syncs this account.'
                : 'Project ID / name default from the JSON when left blank. Stored as a config parameter; never displayed back.'}
            </p>
          </div>
          {error && <p className="text-xs text-red-400">{error}</p>}
          <div className="flex gap-3 pt-1">
            <button type="button" onClick={onClose} className="flex-1 border border-surface-border text-gray-400 hover:text-white text-sm py-2.5 rounded-xl transition-colors">Cancel</button>
            <button type="submit" disabled={loading}
              className="flex-1 bg-brand hover:bg-brand-dark disabled:opacity-40 text-white text-sm font-medium py-2.5 rounded-xl transition-colors flex items-center justify-center gap-2">
              {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Plus className="w-4 h-4" />}
              {loading ? 'Saving…' : (editing ? 'Save Changes' : 'Attach Account')}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

// ── Cloud accounts card ─────────────────────────────────────────────────────
function CloudAccountsCard() {
  const qc = useQueryClient()
  const { setAccounts } = useStore()
  const [showAdd, setShowAdd] = useState(false)
  const [editAccount, setEditAccount] = useState(null)

  const { data, isLoading } = useQuery({
    queryKey: ['accounts'],
    queryFn:  () => accountsApi.list().then((r) => r.data),
  })
  const accounts = data?.accounts || []

  const refresh = () => {
    qc.invalidateQueries(['accounts'])
    accountsApi.list().then((r) => setAccounts(r.data?.accounts || [])).catch(() => {})
  }

  const removeMut = useMutation({
    mutationFn: (id) => accountsApi.remove(id, true),
    onSuccess:  refresh,
  })

  return (
    <div className="bg-surface-card border border-surface-border rounded-xl p-5">
      {showAdd && <AddAccountModal onClose={() => setShowAdd(false)} onSaved={refresh} />}
      {editAccount && (
        <AddAccountModal account={editAccount} onClose={() => setEditAccount(null)} onSaved={refresh} />
      )}
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-sm font-semibold text-white flex items-center gap-2">
          <Cloud className="w-4 h-4 text-brand-light" /> Cloud Accounts
        </h2>
        <button onClick={() => setShowAdd(true)}
          className="flex items-center gap-2 bg-brand hover:bg-brand-dark text-white text-xs font-medium px-3 py-2 rounded-lg transition-colors">
          <Plus className="w-3.5 h-3.5" /> Attach Account
        </button>
      </div>

      {isLoading ? <p className="text-gray-500 text-sm text-center py-6">Loading…</p>
      : accounts.length === 0 ? (
        <p className="text-xs text-gray-600 text-center py-6">No GCP accounts attached yet. Attach one to start ingesting.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="text-gray-500 border-b border-surface-border">
                {['Account', 'Project ID', 'Credentials', 'Resources', 'Status', ''].map((h) => (
                  <th key={h} className="text-left pb-2 font-medium pr-4">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-surface-border">
              {accounts.map((a) => (
                <tr key={a.account_id} className="hover:bg-surface-hover transition-colors">
                  <td className="py-3 pr-4 text-white font-medium">{a.display_name}</td>
                  <td className="py-3 pr-4 text-gray-400 font-mono">{a.gcp_project_id}</td>
                  <td className="py-3 pr-4">
                    {a.has_credentials
                      ? <span className="text-green-400">{a.client_email ? a.client_email : 'Provided'}</span>
                      : <span className="text-amber-400">None (mock)</span>}
                  </td>
                  <td className="py-3 pr-4 text-gray-400">{a.resource_count ?? 0}</td>
                  <td className="py-3 pr-4">
                    <span className={`px-2 py-0.5 rounded-full text-xs ${
                      a.status === 'active' ? 'bg-green-900/30 text-green-400'
                      : a.status === 'ingesting' ? 'bg-blue-900/30 text-blue-400'
                      : a.status === 'error' ? 'bg-red-900/30 text-red-400'
                      : 'bg-surface-border text-gray-400'}`}>{a.status}</span>
                  </td>
                  <td className="py-3">
                    <div className="flex items-center gap-3">
                      <button onClick={() => setEditAccount(a)}
                        className="text-gray-500 hover:text-brand-light transition-colors" title="Edit account / credentials">
                        Edit
                      </button>
                      <button onClick={() => {
                          if (confirm(`Detach ${a.display_name} and delete its ingested data?`)) removeMut.mutate(a.account_id)
                        }}
                        className="text-gray-500 hover:text-red-400 transition-colors" title="Detach account">
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

// ── Main admin page ───────────────────────────────────────────────────────────
export default function AdminPage() {
  const [showInvite,  setShowInvite]  = useState(false)
  const [editingUser, setEditingUser] = useState(null)
  const [editRoles,   setEditRoles]   = useState([])
  const [appNameEdit, setAppNameEdit] = useState('')
  const currentUser = useStore((s) => s.user)
  const { setAppName } = useStore()
  const qc = useQueryClient()

  const { data, isLoading } = useQuery({
    queryKey: ['admin-users'],
    queryFn:  () => usersApi.list().then((r) => r.data),
  })
  const { data: pendingData, isLoading: pendingLoading } = useQuery({
    queryKey: ['pending-users'],
    queryFn:  () => usersApi.pending().then((r) => r.data),
    refetchInterval: 30000,
  })
  const updateMut = useMutation({
    mutationFn: ({ id, updates }) => usersApi.update(id, updates),
    onSuccess:  () => { qc.invalidateQueries(['admin-users']); setEditingUser(null) },
  })
  const saveSettingsMut = useMutation({
    mutationFn: (name) => usersApi.saveSettings({ app_name: name }),
    onSuccess:  (res)  => { setAppName(res.data.app_name); setAppNameEdit('') },
  })

  const users   = data?.users    || []
  const pending = pendingData?.users || []

  const stats = {
    total:     users.length,
    active:    users.filter((u) => u.is_active).length,
    techlead:  users.filter((u) => u.roles?.includes('techlead')).length,
    devops:    users.filter((u) => u.roles?.includes('devops')).length,
  }

  const startEdit = (u) => { setEditingUser(u.user_id); setEditRoles(u.roles || []) }
  const toggleEdit = (role) =>
    setEditRoles((prev) => prev.includes(role) ? prev.filter((r) => r !== role) : [...prev, role])

  return (
    <div className="space-y-6">
      {showInvite && (
        <InviteModal onClose={() => setShowInvite(false)} onInvited={() => qc.invalidateQueries(['admin-users'])} />
      )}

      {/* KPIs */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          { icon: Users,     label: 'Total Users', value: stats.total,    color: 'text-white' },
          { icon: Activity,  label: 'Active',       value: stats.active,   color: 'text-green-400' },
          { icon: Shield,    label: 'Engineering Leads', value: stats.techlead, color: 'text-amber-400' },
          { icon: Settings2, label: 'DevOps',       value: stats.devops,   color: 'text-blue-400' },
        ].map(({ icon: Icon, label, value, color }) => (
          <div key={label} className="bg-surface-card border border-surface-border rounded-xl p-4 flex items-center gap-3">
            <Icon className={`w-5 h-5 ${color} shrink-0`} />
            <div>
              <p className="text-xs text-gray-500">{label}</p>
              <p className={`text-2xl font-bold ${color}`}>{value}</p>
            </div>
          </div>
        ))}
      </div>

      {/* Pending approvals */}
      <div className="bg-surface-card border border-surface-border rounded-xl p-5">
        <h2 className="text-sm font-semibold text-white flex items-center gap-2 mb-4">
          <Clock className="w-4 h-4 text-amber-400" />
          Pending Approvals
          {pending.length > 0 && (
            <span className="ml-1 bg-amber-500/20 text-amber-400 text-xs px-2 py-0.5 rounded-full">{pending.length}</span>
          )}
        </h2>
        {pendingLoading ? (
          <p className="text-xs text-gray-500 text-center py-4">Loading…</p>
        ) : pending.length === 0 ? (
          <p className="text-xs text-gray-600 text-center py-4">No pending requests</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {pending.map((u) => <PendingCard key={u.user_id} user={u} />)}
          </div>
        )}
      </div>

      {/* Active users */}
      <div className="bg-surface-card border border-surface-border rounded-xl p-5">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-sm font-semibold text-white flex items-center gap-2">
            <Users className="w-4 h-4 text-brand-light" /> Team Members
          </h2>
          <button onClick={() => setShowInvite(true)}
            className="flex items-center gap-2 bg-brand hover:bg-brand-dark text-white text-xs font-medium px-3 py-2 rounded-lg transition-colors">
            <UserPlus className="w-3.5 h-3.5" /> Invite Member
          </button>
        </div>

        {isLoading ? <p className="text-gray-500 text-sm text-center py-8">Loading…</p> : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="text-gray-500 border-b border-surface-border">
                  {['Name','Email','Roles','Status','Last Login','Actions'].map((h) => (
                    <th key={h} className="text-left pb-2 font-medium pr-4">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-surface-border">
                {users.map((u) => {
                  const isSelf    = u.user_id === currentUser?.user_id
                  const isEditing = editingUser === u.user_id
                  return (
                  <tr key={u.user_id} className="hover:bg-surface-hover transition-colors">
                    <td className="py-3 pr-4 text-white font-medium">
                      {u.full_name}
                      {isSelf && <span className="ml-2 text-gray-600">(you)</span>}
                    </td>
                    <td className="py-3 pr-4 text-gray-400">{u.email}</td>
                    <td className="py-3 pr-4">
                      {isEditing ? (
                        <div className="flex gap-1 flex-wrap">
                          {ALL_ROLES.map((role) => (
                            <button key={role} onClick={() => toggleEdit(role)}
                              className={`text-xs px-2 py-0.5 rounded-full border transition-colors ${
                                editRoles.includes(role)
                                  ? 'bg-brand/20 border-brand text-brand-light'
                                  : 'border-surface-border text-gray-500'
                              }`}>
                              {ROLE_LABELS[role]}
                            </button>
                          ))}
                        </div>
                      ) : (
                        <div className="flex gap-1 flex-wrap">
                          {u.is_admin && (
                            <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${ROLE_COLORS.admin}`}>admin</span>
                          )}
                          {(u.roles?.length ? u.roles : (u.is_admin ? [] : [u.role])).map((r) => (
                            <span key={r} className={`px-2 py-0.5 rounded-full text-xs font-medium ${ROLE_COLORS[r] || ''}`}>{r}</span>
                          ))}
                        </div>
                      )}
                    </td>
                    <td className="py-3 pr-4">
                      <span className={`px-2 py-0.5 rounded-full text-xs ${u.is_active ? 'bg-green-900/30 text-green-400' : 'bg-red-900/30 text-red-400'}`}>
                        {u.is_active ? 'Active' : 'Inactive'}
                      </span>
                    </td>
                    <td className="py-3 pr-4 text-gray-500">{u.last_login ? new Date(u.last_login).toLocaleDateString() : 'Never'}</td>
                    <td className="py-3">
                      {!isSelf && (
                        <div className="flex items-center gap-3 flex-wrap">
                          {isEditing ? (
                            <>
                              <button onClick={() => updateMut.mutate({ id: u.user_id, updates: { roles: editRoles } })}
                                className="text-xs text-brand-light hover:underline">Save</button>
                              <button onClick={() => setEditingUser(null)} className="text-xs text-gray-500 hover:text-white">Cancel</button>
                            </>
                          ) : (
                            <>
                              <button onClick={() => startEdit(u)} className="text-xs text-gray-500 hover:text-brand-light transition-colors">Edit Roles</button>
                              {u.is_admin ? (
                                <button onClick={() => {
                                  if (confirm(`Revoke admin access from ${u.full_name}?`)) {
                                    updateMut.mutate({ id: u.user_id, updates: { is_admin: false } })
                                  }
                                }}
                                  className="text-xs text-gray-500 hover:text-amber-400 transition-colors">
                                  Revoke Admin
                                </button>
                              ) : (
                                <button onClick={() => {
                                  if (confirm(`Grant full admin access to ${u.full_name}? They'll be able to manage all users.`)) {
                                    updateMut.mutate({ id: u.user_id, updates: { is_admin: true } })
                                  }
                                }}
                                  className="text-xs text-gray-500 hover:text-purple-300 transition-colors">
                                  Make Admin
                                </button>
                              )}
                              <button onClick={() => updateMut.mutate({ id: u.user_id, updates: { is_active: !u.is_active } })}
                                className="text-xs text-gray-500 hover:text-amber-400 transition-colors">
                                {u.is_active ? 'Deactivate' : 'Activate'}
                              </button>
                            </>
                          )}
                        </div>
                      )}
                    </td>
                  </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Cloud accounts */}
      <CloudAccountsCard />

      {/* Org settings */}
      <div className="bg-surface-card border border-surface-border rounded-xl p-5">
        <h2 className="text-sm font-semibold text-white flex items-center gap-2 mb-4">
          <Building2 className="w-4 h-4 text-brand-light" /> Organisation Settings
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div className="space-y-3 text-xs">
            <div><p className="text-gray-500">Cloud Provider</p><p className="text-white">Google Cloud Platform (GCP)</p></div>
            <div><p className="text-gray-500">Demo password</p><p className="text-gray-400 font-mono">demo1234</p></div>
          </div>
          <div>
            <p className="text-xs text-gray-500 mb-2">Rename product</p>
            <div className="flex gap-2">
              <input value={appNameEdit} onChange={(e) => setAppNameEdit(e.target.value)}
                placeholder={useStore.getState().appName}
                className="flex-1 bg-surface border border-surface-border rounded-lg px-3 py-2 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand" />
              <button onClick={() => saveSettingsMut.mutate(appNameEdit)}
                disabled={!appNameEdit.trim() || saveSettingsMut.isPending}
                className="flex items-center gap-1 px-3 py-2 bg-brand hover:bg-brand-dark disabled:opacity-40 text-white text-xs rounded-lg transition-colors">
                <Save className="w-3 h-3" /> Save
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
