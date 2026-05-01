import { useNavigate, Link } from 'react-router-dom'
import { useState } from 'react'
import { Activity, Loader2, Eye, EyeOff } from 'lucide-react'
import { authApi } from '../services/api'
import useStore from '../store'

export default function LoginPage() {
  const [email,    setEmail]    = useState('')
  const [password, setPassword] = useState('')
  const [showPwd,  setShowPwd]  = useState(false)
  const [loading,  setLoading]  = useState(false)
  const [error,    setError]    = useState(null)
  const [showDemo, setShowDemo] = useState(false)
  const { setAuth } = useStore()
  const navigate    = useNavigate()

  const handleLogin = async (e) => {
    e?.preventDefault()
    if (!email || !password) return
    setLoading(true)
    setError(null)
    try {
      const { data } = await authApi.login(email.trim().toLowerCase(), password)
      setAuth(data.user, data.access_token)
      const map = { executive: '/executive', techlead: '/techlead', devops: '/devops', admin: '/admin' }
      navigate(map[data.user.role] || '/')
    } catch (err) {
      setError(err.response?.data?.error || 'Login failed. Check your credentials.')
    } finally {
      setLoading(false)
    }
  }

  const handleDemoLogin = async (persona) => {
    setLoading(true)
    setError(null)
    try {
      const { data } = await authApi.demoLogin(persona)
      setAuth(data.user, data.access_token)
      const map = { executive: '/executive', techlead: '/techlead', devops: '/devops', admin: '/admin' }
      navigate(map[data.user.role] || '/')
    } catch {
      setError('Demo login failed. Is the backend running?')
    } finally {
      setLoading(false)
    }
  }

  const DEMO_USERS = [
    { persona: 'admin',     label: 'Admin',             email: 'admin@scaletech.xyz' },
    { persona: 'executive', label: 'Executive (CFO)',   email: 'cfo@scaletech.xyz' },
    { persona: 'techlead',  label: 'Engineering Lead',  email: 'englead@scaletech.xyz' },
    { persona: 'devops',    label: 'DevOps Engineer',   email: 'devops1@scaletech.xyz' },
  ]

  return (
    <div className="min-h-screen bg-surface flex items-center justify-center p-6">
      <div className="w-full max-w-md">
        {/* Logo */}
        <div className="text-center mb-8">
          <div className="inline-flex items-center justify-center w-14 h-14 bg-brand/20 rounded-2xl mb-4">
            <Activity className="w-7 h-7 text-brand-light" />
          </div>
          <h1 className="text-2xl font-bold text-white">CloudPulse</h1>
          <p className="text-gray-500 text-sm mt-1">AI-Powered DevOps Assistant for Gaming</p>
        </div>

        {/* Login form */}
        <div className="bg-surface-card border border-surface-border rounded-2xl p-6">
          <h2 className="text-sm font-semibold text-white mb-5">Sign in to your account</h2>

          <form onSubmit={handleLogin} className="space-y-4">
            <div>
              <label className="block text-xs text-gray-400 mb-1.5">Work email</label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
                className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand focus:ring-1 focus:ring-brand/50"
                required
                autoFocus
              />
            </div>

            <div>
              <label className="block text-xs text-gray-400 mb-1.5">Password</label>
              <div className="relative">
                <input
                  type={showPwd ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 pr-10 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand focus:ring-1 focus:ring-brand/50"
                  required
                />
                <button
                  type="button"
                  onClick={() => setShowPwd((v) => !v)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-500 hover:text-gray-300"
                >
                  {showPwd ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            {error && (
              <div className="bg-red-900/20 border border-red-800/40 rounded-lg px-3 py-2 text-xs text-red-400">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={!email || !password || loading}
              className="w-full bg-brand hover:bg-brand-dark disabled:opacity-40 text-white font-medium py-2.5 rounded-xl transition-colors flex items-center justify-center gap-2"
            >
              {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : null}
              {loading ? 'Signing in…' : 'Sign In →'}
            </button>
          </form>

          <div className="mt-5 text-center">
            <p className="text-xs text-gray-600">
              New to CCO?{' '}
              <Link to="/register" className="text-brand-light hover:underline">
                Register your organisation
              </Link>
            </p>
          </div>

          {/* Hidden demo section */}
          <div className="mt-6 pt-4 border-t border-surface-border">
            <button
              onClick={() => setShowDemo((v) => !v)}
              className="w-full text-xs text-gray-600 hover:text-gray-400 transition-colors"
            >
              {showDemo ? '▲ Hide demo accounts' : '▼ Developer demo mode'}
            </button>
            {showDemo && (
              <div className="mt-3 grid grid-cols-2 gap-2">
                {DEMO_USERS.map((u) => (
                  <button
                    key={u.persona}
                    onClick={() => handleDemoLogin(u.persona)}
                    disabled={loading}
                    className="text-xs text-left px-3 py-2 rounded-lg bg-surface border border-surface-border hover:border-brand/50 hover:text-white text-gray-400 transition-colors disabled:opacity-40"
                  >
                    <span className="block font-medium text-brand-light">{u.label}</span>
                    <span className="text-gray-600">{u.email}</span>
                  </button>
                ))}
                <p className="col-span-2 text-xs text-gray-700 text-center mt-1">
                  Password: <span className="font-mono text-gray-500">demo1234</span>
                </p>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
