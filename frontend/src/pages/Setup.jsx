import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Building2, Loader2, Eye, EyeOff, ChevronRight } from 'lucide-react'
import { authApi } from '../services/api'
import useStore from '../store'

export default function SetupPage() {
  const [appName,   setAppName]   = useState('')
  const [fullName,  setFullName]  = useState('')
  const [email,     setEmail]     = useState('')
  const [password,  setPassword]  = useState('')
  const [showPwd,   setShowPwd]   = useState(false)
  const [loading,   setLoading]   = useState(false)
  const [error,     setError]     = useState(null)
  const { setAuth, setAppName: storeSetAppName } = useStore()
  const navigate = useNavigate()

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!appName.trim() || !fullName.trim() || !email.trim()) {
      setError('All fields are required'); return
    }
    if (password.length < 8) {
      setError('Password must be at least 8 characters'); return
    }
    setLoading(true); setError(null)
    try {
      const { data } = await authApi.register({
        app_name: appName.trim(),
        full_name: fullName.trim(),
        email: email.trim().toLowerCase(),
        password,
      })
      storeSetAppName(appName.trim())
      setAuth(data.user, data.access_token)
      navigate('/admin', { replace: true })
    } catch (err) {
      setError(err.response?.data?.error || 'Setup failed. Please try again.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-surface flex items-center justify-center p-6">
      <div className="w-full max-w-md">

        <div className="text-center mb-8">
          <div className="inline-flex items-center justify-center w-14 h-14 bg-brand/20 rounded-2xl mb-4">
            <Building2 className="w-7 h-7 text-brand-light" />
          </div>
          <h1 className="text-2xl font-bold text-white">Welcome</h1>
          <p className="text-gray-500 text-sm mt-1">Set up your organisation to get started</p>
        </div>

        <div className="bg-surface-card border border-surface-border rounded-2xl p-6 space-y-5">
          <div>
            <h2 className="text-sm font-semibold text-white mb-1">First-time setup</h2>
            <p className="text-xs text-gray-500">
              You're the first user — your account will be the organisation admin.
            </p>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            {/* Product name */}
            <div>
              <label className="block text-xs text-gray-400 mb-1.5">Product / Organisation name</label>
              <input
                value={appName}
                onChange={(e) => setAppName(e.target.value)}
                placeholder="e.g. NexGen Cloud Ops"
                className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand focus:ring-1 focus:ring-brand/30"
                autoFocus
              />
              <p className="text-xs text-gray-600 mt-1">This name appears throughout the UI.</p>
            </div>

            <hr className="border-surface-border" />
            <p className="text-xs text-gray-500 font-medium">Admin account</p>

            <div>
              <label className="block text-xs text-gray-400 mb-1.5">Full name</label>
              <input
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Jordan Smith"
                className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand focus:ring-1 focus:ring-brand/30"
              />
            </div>

            <div>
              <label className="block text-xs text-gray-400 mb-1.5">Email</label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="admin@company.com"
                className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand focus:ring-1 focus:ring-brand/30"
              />
            </div>

            <div>
              <label className="block text-xs text-gray-400 mb-1.5">Password</label>
              <div className="relative">
                <input
                  type={showPwd ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Min. 8 characters"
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

            <button
              type="submit"
              disabled={loading}
              className="w-full bg-brand hover:bg-brand-dark disabled:opacity-40 text-white font-medium py-2.5 rounded-xl transition-colors flex items-center justify-center gap-2"
            >
              {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <ChevronRight className="w-4 h-4" />}
              {loading ? 'Creating organisation…' : 'Create Organisation & Continue'}
            </button>
          </form>
        </div>
      </div>
    </div>
  )
}
