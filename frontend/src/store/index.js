import { create } from 'zustand'

const ROLE_PRIORITY = { devops: 1, techlead: 2, executive: 3 }

function lowestRole(roles) {
  const ui = (roles || []).filter((r) => r in ROLE_PRIORITY)
  if (!ui.length) return null
  return ui.reduce((a, b) => (ROLE_PRIORITY[a] <= ROLE_PRIORITY[b] ? a : b))
}

function load(key, parse = false) {
  try {
    const v = localStorage.getItem(key)
    return parse ? (v ? JSON.parse(v) : null) : v || null
  } catch { return null }
}

const storedUser  = load('cco_user', true)
const storedRoles = load('cco_roles', true) || (storedUser ? [storedUser.role].filter(Boolean) : [])
const storedActive = load('cco_active_role') || lowestRole(storedRoles) || storedUser?.role || null
const storedAccount = load('cco_active_account') || 'all'

const useStore = create((set, get) => ({
  user:       storedUser,
  token:      load('cco_token'),
  roles:      storedRoles,       // all assigned roles e.g. ["techlead","devops"]
  activeRole: storedActive,      // currently viewed role
  appName:    load('cco_app_name') || 'CloudPulse',
  accounts:        [],           // [{account_id, display_name, gcp_project_id, ...}]
  activeAccountId: storedAccount, // 'all' (aggregated) or a CloudAccount.account_id

  setAuth: (user, token) => {
    const roles  = user.roles?.length ? user.roles : [user.role].filter(Boolean)
    const active = lowestRole(roles) || user.role
    localStorage.setItem('cco_user',        JSON.stringify(user))
    localStorage.setItem('cco_token',       token)
    localStorage.setItem('cco_roles',       JSON.stringify(roles))
    localStorage.setItem('cco_active_role', active)
    localStorage.setItem('cco_persona',     active)
    set({ user, token, roles, activeRole: active })
  },

  switchRole: (role) => {
    localStorage.setItem('cco_active_role', role)
    localStorage.setItem('cco_persona',     role)
    set({ activeRole: role })
  },

  setAccounts: (accounts) => set({ accounts: accounts || [] }),

  setActiveAccount: (accountId) => {
    const id = accountId || 'all'
    localStorage.setItem('cco_active_account', id)
    set({ activeAccountId: id })
  },

  setAppName: (name) => {
    localStorage.setItem('cco_app_name', name)
    set({ appName: name })
  },

  logout: () => {
    ['cco_user','cco_token','cco_roles','cco_active_role','cco_persona','cco_app_name','cco_active_account']
      .forEach((k) => localStorage.removeItem(k))
    set({ user: null, token: null, roles: [], activeRole: null, appName: 'CloudPulse',
          accounts: [], activeAccountId: 'all' })
  },
}))

export default useStore
