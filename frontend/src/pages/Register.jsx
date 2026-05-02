import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Loader2, Eye, EyeOff, Clock } from 'lucide-react'
import { authApi } from '../services/api'
import useStore from '../store'

// Self-signup is scoped to the three dashboard roles. `admin` must be granted
// by an existing admin from the Admin panel — it's never self-selectable.
const ROLE_OPTIONS = [
  { value: 'devops',    label: 'DevOps Engineer',   blurb: 'Day-to-day infra operations, right-sizing, remediation.' },
  { value: 'techlead',  label: 'Engineering Lead',  blurb: 'Architecture, reliability trade-offs, optimisation planning.' },
  { value: 'executive', label: 'Executive',         blurb: 'Cost forecasts, savings strategy, board-level reporting.' },
]

export default function RegisterPage() {
  const [fullName,  setFullName]  = useState('')
  const [email,     setEmail]     = useState('')
  const [password,  setPassword]  = useState('')
  const [role,      setRole]      = useState('devops')
  const [showPwd,   setShowPwd]   = useState(false)
  const [loading,   setLoading]   = useState(false)
  const [error,     setError]     = useState(null)
  const [pending,   setPending]   = useState(false)
  const appName = useStore((s) => s.appName)

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (password.length < 8) { setError('Password must be at least 8 characters'); return }
    setLoading(true); setError(null)
    try {
      await authApi.register({
        full_name: fullName.trim(),
        email: email.trim().toLowerCase(),
        password,
        requested_role: role,
      })
      setPending(true)
    } catch (err) {
      const msg = err.response?.data?.error || 'Registration failed.'
      // If first user accidentally hits /register instead of /setup
      if (err.response?.data?.access_token) {
        window.location.href = '/admin'
        return
      }
      setError(msg)
    } finally {
      setLoading(false)
    }
  }

  if (pending) {
    const chosen = ROLE_OPTIONS.find((r) => r.value === role)
    return (
      <div className="min-h-screen bg-surface flex items-center justify-center p-6">
        <div className="w-full max-w-md text-center">
          <div className="inline-flex items-center justify-center w-16 h-16 bg-amber-500/20 rounded-2xl mb-5">
            <Clock className="w-8 h-8 text-amber-400" />
          </div>
          <h1 className="text-xl font-bold text-white mb-2">Registration submitted</h1>
          <p className="text-gray-400 text-sm mb-6">
            Your account is <span className="text-amber-400 font-medium">pending admin approval</span>.
            You'll be able to log in once an administrator reviews and approves your account.
          </p>
          <div className="bg-surface-card border border-surface-border rounded-xl p-4 text-left space-y-2 mb-6">
            <p className="text-xs text-gray-500">Registered as</p>
            <p className="text-sm text-white font-medium">{fullName}</p>
            <p className="text-xs text-gray-400">{email}</p>
            {chosen && (
              <p className="text-xs text-brand-light pt-1">Requested role: {chosen.label}</p>
            )}
          </div>
          <Link to="/login" className="text-brand-light text-sm hover:underline">
            ← Back to sign in
          </Link>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-surface flex items-center justify-center p-6">
      <div className="w-full max-w-md">
        <div className="text-center mb-8">
          <h1 className="text-2xl font-bold text-white">{appName}</h1>
          <p className="text-gray-500 text-sm mt-1">Request access to your organisation</p>
        </div>

        <div className="bg-surface-card border border-surface-border rounded-2xl p-6">
          <h2 className="text-sm font-semibold text-white mb-5">Create your account</h2>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-xs text-gray-400 mb-1.5">Full name</label>
              <input
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Jordan Smith"
                required
                className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand focus:ring-1 focus:ring-brand/30"
              />
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1.5">Work email</label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
                required
                className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand focus:ring-1 focus:ring-brand/30"
              />
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1.5">Your role</label>
              <select
                value={role}
                onChange={(e) => setRole(e.target.value)}
                className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white focus:outline-none focus:border-brand focus:ring-1 focus:ring-brand/30"
              >
                {ROLE_OPTIONS.map((r) => (
                  <option key={r.value} value={r.value}>{r.label}</option>
                ))}
              </select>
              <p className="text-[11px] text-gray-500 mt-1.5">
                {ROLE_OPTIONS.find((r) => r.value === role)?.blurb}
              </p>
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1.5">Password</label>
              <div className="relative">
                <input
                  type={showPwd ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Min. 8 characters"
                  required
                  className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 pr-10 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand focus:ring-1 focus:ring-brand/30"
                />
                <button type="button" onClick={() => setShowPwd(v => !v)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-500 hover:text-gray-300">
                  {showPwd ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            {error && (
              <div className="bg-red-900/20 border border-red-800/40 rounded-lg px-3 py-2 text-xs text-red-400">
                {error}
              </div>
            )}

            <div className="bg-amber-900/10 border border-amber-800/30 rounded-lg px-3 py-2.5 text-xs text-amber-400/80">
              Your account will require admin approval before you can log in.
            </div>

            <button
              type="submit"
              disabled={loading || !email || !password || !fullName}
              className="w-full bg-brand hover:bg-brand-dark disabled:opacity-40 text-white font-medium py-2.5 rounded-xl transition-colors flex items-center justify-center gap-2"
            >
              {loading && <Loader2 className="w-4 h-4 animate-spin" />}
              {loading ? 'Submitting…' : 'Request Access'}
            </button>
          </form>

          <p className="text-xs text-center text-gray-600 mt-4">
            Already have an account?{' '}
            <Link to="/login" className="text-brand-light hover:underline">Sign in</Link>
          </p>
        </div>
      </div>
    </div>
  )
}
