import { useEffect } from 'react'
import { BrowserRouter, Routes, Route, Navigate, useNavigate } from 'react-router-dom'
import useStore from './store'
import Layout from './components/Layout'
import LoginPage from './pages/Login'
import SetupPage from './pages/Setup'
import RegisterPage from './pages/Register'
import AcceptInvitePage from './pages/AcceptInvite'
import AdminPage from './pages/Admin'
import { authApi } from './services/api'

// Executive sub-pages
import ExecDashboard  from './pages/Executive/Dashboard'
import ExecSavings    from './pages/Executive/Savings'
import ExecSecurity   from './pages/Executive/Security'

// TechLead sub-pages
import TechDashboard    from './pages/TechLead/Dashboard'
import TechSavings      from './pages/TechLead/Savings'
import TechSecurity     from './pages/TechLead/Security'
import TechReliability  from './pages/TechLead/Reliability'
import TechOptimization from './pages/TechLead/Optimization'

// DevOps sub-pages
import DevDashboard          from './pages/DevOps/Dashboard'
import DevSecurity           from './pages/DevOps/Security'
import DevOptimise           from './pages/DevOps/Optimise'
import DevManagedServices    from './pages/DevOps/ManagedServices'
import DevStorageManagement  from './pages/DevOps/StorageManagement'
import DevNetworkOptimisations from './pages/DevOps/NetworkOptimisations'

// Executive extra
import ExecSavingsByCategory from './pages/Executive/SavingsByCategory'

import AIAssist from './pages/AIAssist'

// ── Setup check on first load ─────────────────────────────────────────────────
function SetupGuard({ children }) {
  const { setAppName, token } = useStore()
  const navigate = useNavigate()

  useEffect(() => {
    authApi.setupStatus()
      .then(({ data }) => {
        if (data.app_name) setAppName(data.app_name)
        if (!data.setup_complete && !token) navigate('/setup', { replace: true })
      })
      .catch(() => {})
  }, []) // eslint-disable-line

  return children
}

function PrivateRoute({ children }) {
  const token = useStore((s) => s.token)
  return token ? children : <Navigate to="/login" replace />
}

/** Role access: admin sees everything; others need the route role in their roles array */
function RoleRoute({ children, allowed }) {
  const { user, roles } = useStore()
  if (!user) return <Navigate to="/login" replace />
  if (user.is_admin || user.role === 'admin') return children
  if (allowed.some((r) => roles.includes(r) || user.role === r)) return children
  // redirect to their default dashboard
  const lowest = roles[0] || user.role
  const map = { executive: '/executive/dashboard', techlead: '/techlead/dashboard', devops: '/devops/dashboard', admin: '/admin' }
  return <Navigate to={map[lowest] || '/login'} replace />
}

function DefaultRedirect() {
  const { user, activeRole } = useStore()
  if (!user) return <Navigate to="/login" replace />
  const role = activeRole || user.role
  const map = { executive: '/executive/dashboard', techlead: '/techlead/dashboard', devops: '/devops/dashboard', admin: '/admin' }
  return <Navigate to={map[role] || '/executive/dashboard'} replace />
}

export default function App() {
  return (
    <BrowserRouter>
      <SetupGuard>
        <Routes>
          <Route path="/login"               element={<LoginPage />} />
          <Route path="/setup"               element={<SetupPage />} />
          <Route path="/register"            element={<RegisterPage />} />
          <Route path="/accept-invite/:token" element={<AcceptInvitePage />} />

          <Route path="/" element={<PrivateRoute><Layout /></PrivateRoute>}>
            <Route index element={<DefaultRedirect />} />

            {/* Executive */}
            <Route path="executive" element={<Navigate to="/executive/dashboard" replace />} />
            <Route path="executive/dashboard" element={<RoleRoute allowed={['executive']}><ExecDashboard /></RoleRoute>} />
            <Route path="executive/savings"   element={<RoleRoute allowed={['executive']}><ExecSavings /></RoleRoute>} />
            <Route path="executive/categories" element={<RoleRoute allowed={['executive']}><ExecSavingsByCategory /></RoleRoute>} />
            <Route path="executive/security"  element={<RoleRoute allowed={['executive']}><ExecSecurity /></RoleRoute>} />
            <Route path="executive/ai"        element={<RoleRoute allowed={['executive','techlead','devops']}><AIAssist /></RoleRoute>} />

            {/* TechLead */}
            <Route path="techlead" element={<Navigate to="/techlead/dashboard" replace />} />
            <Route path="techlead/dashboard"    element={<RoleRoute allowed={['techlead']}><TechDashboard /></RoleRoute>} />
            <Route path="techlead/reliability"  element={<RoleRoute allowed={['techlead']}><TechReliability /></RoleRoute>} />
            <Route path="techlead/optimization" element={<RoleRoute allowed={['techlead']}><TechOptimization /></RoleRoute>} />
            <Route path="techlead/savings"      element={<RoleRoute allowed={['techlead']}><TechSavings /></RoleRoute>} />
            <Route path="techlead/security"     element={<RoleRoute allowed={['techlead']}><TechSecurity /></RoleRoute>} />
            <Route path="techlead/ai"           element={<RoleRoute allowed={['executive','techlead','devops']}><AIAssist /></RoleRoute>} />

            {/* DevOps */}
            <Route path="devops" element={<Navigate to="/devops/dashboard" replace />} />
            <Route path="devops/dashboard" element={<RoleRoute allowed={['devops']}><DevDashboard /></RoleRoute>} />
            <Route path="devops/security"  element={<RoleRoute allowed={['devops']}><DevSecurity /></RoleRoute>} />
            <Route path="devops/optimise"  element={<RoleRoute allowed={['devops']}><DevOptimise /></RoleRoute>} />
            <Route path="devops/services"  element={<RoleRoute allowed={['devops']}><DevManagedServices /></RoleRoute>} />
            <Route path="devops/storage"   element={<RoleRoute allowed={['devops']}><DevStorageManagement /></RoleRoute>} />
            <Route path="devops/network"   element={<RoleRoute allowed={['devops']}><DevNetworkOptimisations /></RoleRoute>} />
            <Route path="devops/ai"        element={<RoleRoute allowed={['executive','techlead','devops']}><AIAssist /></RoleRoute>} />

            <Route path="admin" element={<RoleRoute allowed={['admin']}><AdminPage /></RoleRoute>} />
          </Route>

          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </SetupGuard>
    </BrowserRouter>
  )
}
