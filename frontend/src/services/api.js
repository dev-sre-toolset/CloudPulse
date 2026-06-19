import axios from 'axios'

const BASE = import.meta.env.VITE_API_BASE_URL || ''

const api = axios.create({ baseURL: BASE })

// Attach JWT from localStorage
api.interceptors.request.use((cfg) => {
  const token = localStorage.getItem('cco_token')
  if (token) cfg.headers.Authorization = `Bearer ${token}`

  // Inject the selected account into account-scoped endpoints. 'all' (or unset)
  // means the aggregated view, so we omit the param and let the backend return
  // org-wide data. Account management endpoints are intentionally excluded.
  const url = cfg.url || ''
  const scoped = /\/v1\/(dashboard|recommendations|query)\b/.test(url)
  if (scoped) {
    const acct = localStorage.getItem('cco_active_account')
    if (acct && acct !== 'all') {
      cfg.params = { ...(cfg.params || {}), account_id: acct }
    }
  }
  return cfg
})

// ── Auth ──────────────────────────────────────────────────────────────────────
export const authApi = {
  setupStatus:  ()              => api.get('/v1/auth/setup-status'),
  login:        (email, password) => api.post('/v1/auth/login', { email, password }),
  register:     (data)          => api.post('/v1/auth/register', data),
  invite:       (data)          => api.post('/v1/auth/invite', data),
  acceptInvite: (data)          => api.post('/v1/auth/accept-invite', data),
  me:           ()              => api.get('/v1/auth/me'),
  demoLogin:    (persona)       => api.post('/v1/auth/demo', { persona }),
}

// ── Dashboards ────────────────────────────────────────────────────────────────
export const executiveApi = {
  getDashboard:        ()       => api.get('/v1/dashboard/executive'),
  getServiceBreakdown: (params) => api.get('/v1/dashboard/executive/service-breakdown', { params }),
  getSavings:          ()       => api.get('/v1/dashboard/executive/savings'),
  getSecurity:         ()       => api.get('/v1/dashboard/executive/security'),
  getCostTrend:        (months = 14) => api.get('/v1/dashboard/executive/cost-trend', { params: { months } }),
}

export const techleadApi = {
  getDashboard:    () => api.get('/v1/dashboard/techlead'),
  getSavings:      () => api.get('/v1/dashboard/techlead/savings'),
  getSecurity:     () => api.get('/v1/dashboard/techlead/security'),
  getReliability:  () => api.get('/v1/dashboard/techlead/reliability'),
  getOptimization: () => api.get('/v1/dashboard/techlead/optimization'),
}

export const devopsApi = {
  getDashboard: (params = {}) => api.get('/v1/dashboard/devops', { params }),
  getSecurity:  ()             => api.get('/v1/dashboard/devops/security'),
  getOptimise:  (params = {}) => api.get('/v1/dashboard/devops/optimise', { params }),
}

// ── Tasks ─────────────────────────────────────────────────────────────────────
export const tasksApi = {
  list:      (params = {}) => api.get('/v1/tasks/', { params }),
  create:    (data)        => api.post('/v1/tasks/', data),
  get:       (id)          => api.get(`/v1/tasks/${id}`),
  update:    (id, data)    => api.put(`/v1/tasks/${id}`, data),
  assign:    (id, user_id) => api.put(`/v1/tasks/${id}/assign`, { assigned_to: user_id }),
  addNote:   (id, text)    => api.post(`/v1/tasks/${id}/notes`, { text }),
  delete:    (id)          => api.delete(`/v1/tasks/${id}`),
  orgUsers:  ()            => api.get('/v1/tasks/users'),
}

// ── Resources ─────────────────────────────────────────────────────────────────
export const resourcesApi = {
  get:             (id)            => api.get(`/v1/resources/${id}`),
  getMetrics:      (id, period)    => api.get(`/v1/resources/${id}/metrics`, { params: { period } }),
  getChecks:       (id)            => api.get(`/v1/resources/${id}/checks`),
  getRecommendations: (id)         => api.get(`/v1/resources/${id}/recommendations`),
  getTasks:        (id)            => api.get(`/v1/resources/${id}/tasks`),
}

// ── Users (admin) ─────────────────────────────────────────────────────────────
export const usersApi = {
  list:        ()           => api.get('/v1/users/'),
  pending:     ()           => api.get('/v1/users/pending'),
  approve:     (id, roles)  => api.post(`/v1/users/${id}/approve`, { roles }),
  reject:      (id)         => api.post(`/v1/users/${id}/reject`),
  update:      (id, data)   => api.put(`/v1/users/${id}`, data),
  remove:      (id)         => api.delete(`/v1/users/${id}`),
  getSettings: ()           => api.get('/v1/users/settings'),
  saveSettings:(data)       => api.put('/v1/users/settings', data),
}

// ── Queries / Chat ────────────────────────────────────────────────────────────
export const queryApi = {
  submit:  (payload) => api.post('/v1/query/submit', payload),
  status:  (id)      => api.get(`/v1/query/status/${id}`),
  history: () => api.get('/v1/query/history'),
}

// ── Recommendations ───────────────────────────────────────────────────────────
export const recsApi = {
  list:         (params = {}) => api.get('/v1/recommendations/', { params }),
  updateStatus: (id, status)  => api.put(`/v1/recommendations/${id}/status`, { new_status: status }),
}

// ── Extended services (new DevOps pages) ──────────────────────────────────────
export const servicesApi = {
  all: () => api.get('/v1/dashboard/devops/services'),
}

// ── Cloud accounts (admin onboarding) ─────────────────────────────────────────
export const accountsApi = {
  list:   ()      => api.get('/v1/onboarding/accounts'),
  create: (data)  => api.post('/v1/onboarding/accounts', data),
  update: (id, data) => api.put(`/v1/onboarding/accounts/${id}`, data),
  remove: (id, hard = false) => api.delete(`/v1/onboarding/accounts/${id}`, { params: hard ? { hard: true } : {} }),
  reingest: ()    => api.post('/v1/onboarding/reingest'),
}

export default api
