import { useState, useRef, useEffect } from 'react'
import { RefreshCw, ChevronDown } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { useLocation, useNavigate } from 'react-router-dom'
import useStore from '../../store'

const ROLE_LABELS = {
  executive: 'Executive',
  techlead:  'Engineering Lead',
  devops:    'DevOps Engineer',
}

const ROLE_COLORS = {
  executive: 'text-blue-400 bg-blue-500/10 border-blue-500/20',
  techlead:  'text-amber-400 bg-amber-500/10 border-amber-500/20',
  devops:    'text-green-400 bg-green-500/10 border-green-500/20',
}

const SUBTITLES = {
  '/executive': { base: 'Executive',        sub: 'Strategic Financial Planning' },
  '/techlead':  { base: 'Engineering Lead', sub: 'Reliability, Architecture & Security' },
  '/devops':    { base: 'DevOps',           sub: 'Tactical Optimisation & Config' },
  '/admin':     { base: 'Admin',            sub: 'User Management & Settings' },
}
const PAGE_LABELS = {
  dashboard: 'Dashboard', savings: 'Saving Opportunities',
  security: 'Security Vulnerabilities', optimise: 'Optimise',
  reliability: 'Reliability Improvements',
  optimization: 'Optimization Opportunities',
  ai: 'AI Assist',
}

function getTitle(pathname) {
  const prefix = Object.keys(SUBTITLES).find((k) => pathname.startsWith(k))
  if (!prefix) return { title: 'CCO', sub: '' }
  const { base, sub } = SUBTITLES[prefix]
  const segment = pathname.replace(prefix + '/', '')
  const page = PAGE_LABELS[segment] || ''
  return {
    title: page ? `${base} — ${page}` : `${base} Dashboard`,
    sub,
  }
}

export default function TopBar() {
  const qc = useQueryClient()
  const { pathname } = useLocation()
  const navigate     = useNavigate()
  const { user, roles, activeRole, switchRole, appName,
          accounts, activeAccountId, setActiveAccount } = useStore()

  const [open, setOpen] = useState(false)
  const ref = useRef(null)

  useEffect(() => {
    function handleClickOutside(e) {
      if (ref.current && !ref.current.contains(e.target)) setOpen(false)
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [])

  const { title, sub } = getTitle(pathname)

  const switchableRoles = (roles || []).filter((r) => r !== activeRole)
  const isAdmin = user?.is_admin || user?.role === 'admin'

  const handleSwitch = (role) => {
    setOpen(false)
    switchRole(role)
    const map = {
      executive: '/executive/dashboard',
      techlead:  '/techlead/dashboard',
      devops:    '/devops/dashboard',
    }
    if (map[role]) navigate(map[role])
  }

  const handleAccountChange = (e) => {
    setActiveAccount(e.target.value)
    // Re-fetch every account-scoped view with the new selection.
    qc.invalidateQueries()
  }

  return (
    <header className="flex items-center justify-between px-6 py-3 bg-surface-card border-b border-surface-border shrink-0">
      <div>
        <h1 className="text-base font-semibold text-white">{title}</h1>
        <p className="text-xs text-gray-500">{sub}</p>
      </div>

      <div className="flex items-center gap-3">
        <span className="text-xs text-gray-600 hidden sm:block">{appName}</span>

        {accounts && accounts.length > 0 && (
          <select
            value={activeAccountId || 'all'}
            onChange={handleAccountChange}
            title="Cloud account"
            className="text-xs px-2.5 py-1.5 rounded-lg border border-surface-border bg-surface text-gray-300 focus:outline-none focus:border-brand max-w-[200px]"
          >
            <option value="all">All accounts (aggregated)</option>
            {accounts.map((a) => (
              <option key={a.account_id} value={a.account_id}>
                {a.display_name || a.gcp_project_id}
              </option>
            ))}
          </select>
        )}

        {(switchableRoles.length > 0 || isAdmin) && (
          <div className="relative" ref={ref}>
            <button
              onClick={() => setOpen((o) => !o)}
              className={`flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-lg border transition-colors ${
                ROLE_COLORS[activeRole] || 'text-gray-400 bg-surface-border border-surface-border'
              }`}
            >
              {ROLE_LABELS[activeRole] || activeRole}
              <ChevronDown className={`w-3 h-3 transition-transform ${open ? 'rotate-180' : ''}`} />
            </button>

            {open && (
              <div className="absolute right-0 top-full mt-1 w-40 bg-surface-card border border-surface-border rounded-xl shadow-xl z-50 overflow-hidden">
                <div className="px-3 py-2 border-b border-surface-border">
                  <p className="text-[10px] text-gray-600 uppercase tracking-wider">Switch view</p>
                </div>
                {(isAdmin ? ['executive', 'techlead', 'devops'] : (roles || [])).map((role) => (
                  <button
                    key={role}
                    onClick={() => handleSwitch(role)}
                    className={`w-full text-left px-3 py-2 text-xs flex items-center justify-between transition-colors hover:bg-surface-hover ${
                      role === activeRole ? 'text-white font-medium' : 'text-gray-400'
                    }`}
                  >
                    {ROLE_LABELS[role] || role}
                    {role === activeRole && <span className="w-1.5 h-1.5 rounded-full bg-brand-light" />}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        <button
          onClick={() => qc.invalidateQueries()}
          className="flex items-center gap-1.5 text-xs text-gray-400 hover:text-white bg-surface-border hover:bg-surface-hover px-3 py-1.5 rounded-lg transition-colors"
        >
          <RefreshCw className="w-3 h-3" />
          Refresh
        </button>
      </div>
    </header>
  )
}
