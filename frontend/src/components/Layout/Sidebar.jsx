import { NavLink, useNavigate } from 'react-router-dom'
import {
  Zap, LogOut, Activity, Settings,
  TrendingDown, ShieldAlert, Bot, LayoutDashboard,
  Database, HardDrive, Network, PieChart,
  ShieldCheck, Wrench,
} from 'lucide-react'
import useStore from '../../store'
import clsx from 'clsx'

const ROLE_NAV = {
  executive: [
    { section: 'Overview',  items: [{ to: '/executive/dashboard', icon: LayoutDashboard, label: 'Dashboard' }] },
    { section: 'Strategy',  items: [
      { to: '/executive/savings',    icon: TrendingDown, label: 'Saving Opportunities' },
      { to: '/executive/categories', icon: PieChart,     label: 'Savings by Category' },
      { to: '/executive/security',   icon: ShieldAlert,  label: 'Security Vulnerabilities' },
    ]},
    { section: 'AI',        items: [{ to: '/executive/ai', icon: Bot, label: 'AI Assist' }] },
  ],
  techlead: [
    { section: 'Overview',    items: [{ to: '/techlead/dashboard', icon: LayoutDashboard, label: 'Dashboard' }] },
    { section: 'Architecture', items: [
      { to: '/techlead/reliability',  icon: ShieldCheck,  label: 'Reliability Improvements' },
      { to: '/techlead/optimization', icon: Wrench,       label: 'Optimization Opportunities' },
    ]},
    { section: 'Planning',    items: [
      { to: '/techlead/savings',  icon: TrendingDown, label: 'Saving Opportunities' },
      { to: '/techlead/security', icon: ShieldAlert,  label: 'Security Vulnerabilities' },
    ]},
    { section: 'AI',          items: [{ to: '/techlead/ai', icon: Bot, label: 'AI Assist' }] },
  ],
  devops: [
    { section: 'Overview',    items: [{ to: '/devops/dashboard', icon: LayoutDashboard, label: 'Dashboard' }] },
    { section: 'Operations',  items: [
      { to: '/devops/security', icon: ShieldAlert, label: 'Security' },
      { to: '/devops/optimise', icon: Zap,         label: 'Optimise' },
      { to: '/devops/services', icon: Database,    label: 'Managed Services' },
      { to: '/devops/storage',  icon: HardDrive,   label: 'Storage' },
      { to: '/devops/network',  icon: Network,     label: 'Network' },
    ]},
    { section: 'AI',          items: [{ to: '/devops/ai', icon: Bot, label: 'AI Assist' }] },
  ],
  admin: [
    { section: 'Admin', items: [{ to: '/admin', icon: Settings, label: 'Admin Panel' }] },
  ],
}

const ROLE_COLORS = {
  admin:     'bg-purple-500/20 text-purple-300',
  executive: 'bg-blue-500/20   text-blue-300',
  techlead:  'bg-amber-500/20  text-amber-300',
  devops:    'bg-green-500/20  text-green-300',
}

const ROLE_LABELS = {
  admin: 'Admin', executive: 'Executive', techlead: 'Engineering Lead', devops: 'DevOps Engineer',
}

export default function Sidebar() {
  const { user, logout, activeRole, appName } = useStore()
  const navigate  = useNavigate()
  const isAdmin   = user?.is_admin || user?.role === 'admin'
  const role      = activeRole || user?.role || 'devops'
  const baseSections = isAdmin && !activeRole
    ? ROLE_NAV.admin
    : (ROLE_NAV[role] || ROLE_NAV.devops)

  // Admin users always get an Admin Panel link pinned at the bottom of the nav
  const sections = (isAdmin && activeRole && activeRole !== 'admin')
    ? [...baseSections, { section: 'Admin', items: [{ to: '/admin', icon: Settings, label: 'Admin Panel' }] }]
    : baseSections

  return (
    <aside className="w-56 flex flex-col bg-surface-card border-r border-surface-border shrink-0">
      {/* Logo — dynamic app name */}
      <div className="flex items-center gap-2 px-4 py-5 border-b border-surface-border">
        <Activity className="text-brand w-6 h-6" />
        <span className="font-bold text-white text-sm tracking-wide truncate">{appName}</span>
      </div>

      {/* Sectioned nav */}
      <nav className="flex-1 px-2 py-3 space-y-4 overflow-y-auto">
        {sections.map(({ section, items }) => (
          <div key={section}>
            <p className="px-3 mb-1 text-[10px] font-semibold uppercase tracking-widest text-gray-600">
              {section}
            </p>
            <div className="space-y-0.5">
              {items.map(({ to, icon: Icon, label }) => (
                <NavLink
                  key={to}
                  to={to}
                  className={({ isActive }) =>
                    clsx(
                      'flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-colors',
                      isActive
                        ? 'bg-brand/20 text-brand-light'
                        : 'text-gray-400 hover:bg-surface-hover hover:text-white',
                    )
                  }
                >
                  <Icon className="w-4 h-4 shrink-0" />
                  <span className="truncate">{label}</span>
                </NavLink>
              ))}
            </div>
          </div>
        ))}
      </nav>

      {/* User footer */}
      <div className="px-4 py-4 border-t border-surface-border space-y-2">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="text-sm font-medium text-white truncate">{user?.full_name || 'User'}</p>
            <p className="text-xs text-gray-500 truncate">{user?.email || ''}</p>
          </div>
          <button
            onClick={() => { logout(); navigate('/login') }}
            className="text-gray-500 hover:text-red-400 transition-colors shrink-0 mt-0.5"
            title="Logout"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
        <span className={clsx('inline-block text-xs px-2 py-0.5 rounded-full font-medium', ROLE_COLORS[isAdmin ? 'admin' : role])}>
          {isAdmin ? 'Admin' : (ROLE_LABELS[role] || role)}
        </span>
      </div>
    </aside>
  )
}
