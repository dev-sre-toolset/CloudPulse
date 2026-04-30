import { useState } from 'react'
import { useNavigate, useParams, Link } from 'react-router-dom'
import { Activity, Loader2 } from 'lucide-react'
import { authApi } from '../services/api'
import useStore from '../store'

export default function AcceptInvitePage() {
  const { token }          = useParams()
  const [fullName, setFullName]   = useState('')
  const [password, setPassword]   = useState('')
  const [confirm,  setConfirm]    = useState('')
  const [loading,  setLoading]    = useState(false)
  const [error,    setError]      = useState(null)
  const { setAuth } = useStore()
  const navigate    = useNavigate()

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (password.length < 8) { setError('Password must be at least 8 characters'); return }
    if (password !== confirm) { setError('Passwords do not match'); return }
    setLoading(true)
    setError(null)
    try {
      const { data } = await authApi.acceptInvite({ invite_token: token, password, full_name: fullName })
      setAuth(data.user, data.access_token)
      const map = { executive: '/executive', techlead: '/techlead', devops: '/devops', admin: '/admin' }
      navigate(map[data.user.role] || '/')
    } catch (err) {
      setError(err.response?.data?.error || 'Failed to accept invite. The link may have expired.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-surface flex items-center justify-center p-6">
      <div className="w-full max-w-md">
        <div className="text-center mb-8">
          <div className="inline-flex items-center justify-center w-14 h-14 bg-brand/20 rounded-2xl mb-4">
            <Activity className="w-7 h-7 text-brand-light" />
          </div>
          <h1 className="text-2xl font-bold text-white">Accept Invitation</h1>
          <p className="text-gray-500 text-sm mt-1">Set your password to activate your account</p>
        </div>

        <div className="bg-surface-card border border-surface-border rounded-2xl p-6">
          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-xs text-gray-400 mb-1.5">Your full name</label>
              <input type="text" value={fullName} onChange={(e) => setFullName(e.target.value)}
                placeholder="Your Name"
                className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand" />
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1.5">Password *</label>
              <input type="password" value={password} onChange={(e) => setPassword(e.target.value)}
                placeholder="Min 8 characters"
                className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand" required />
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1.5">Confirm password *</label>
              <input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)}
                placeholder="••••••••"
                className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2.5 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand" required />
            </div>
            {error && <div className="bg-red-900/20 border border-red-800/40 rounded-lg px-3 py-2 text-xs text-red-400">{error}</div>}
            <button type="submit" disabled={loading}
              className="w-full bg-brand hover:bg-brand-dark disabled:opacity-40 text-white font-medium py-2.5 rounded-xl transition-colors flex items-center justify-center gap-2">
              {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : null}
              {loading ? 'Activating…' : 'Activate Account →'}
            </button>
          </form>
        </div>
      </div>
    </div>
  )
}
