import { useState, useRef, useEffect } from 'react'
import { MessageSquare, Send, ChevronDown, Bot, User, RotateCcw } from 'lucide-react'
import { queryApi } from '../../services/api'
import useStore from '../../store'
import ReactMarkdown from 'react-markdown'
import clsx from 'clsx'

const SAMPLE_PROMPTS = {
  executive: [
    'What is the 6-month projected cost if we migrate EU cluster to spot instances?',
    'Show ROI if we implement all current recommendations',
    'Which game title costs the most per active player?',
  ],
  techlead: [
    'Show production resources with compliance score below 80',
    'Which Kubernetes clusters are approaching EOL?',
    'List critical security findings requiring immediate remediation',
  ],
  devops: [
    'Generate Terraform snippet to right-size db-galaxy-siege-prod-main',
    'Which instances can be converted to spot pricing safely?',
    'What IOPS changes will reduce storage costs the most?',
  ],
}

export default function ChatAssistant() {
  const [open, setOpen]         = useState(false)
  const [messages, setMessages] = useState([])
  const [input, setInput]       = useState('')
  const [loading, setLoading]   = useState(false)
  const persona = useStore((s) => s.user?.role) || 'devops'
  const bottomRef = useRef(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const newChat = () => {
    setMessages([])
    setInput('')
  }

  const send = async (text) => {
    const q = text || input.trim()
    if (!q || loading) return
    setInput('')
    setMessages((m) => [...m, { role: 'user', content: q }])
    setLoading(true)
    try {
      const { data } = await queryApi.submit({ persona, query_text: q })
      setMessages((m) => [...m, {
        role: 'assistant',
        content: data.response_text || 'No response.',
        data: data.response_data_json,
      }])
    } catch {
      setMessages((m) => [...m, { role: 'assistant', content: 'Error contacting AI service.' }])
    } finally {
      setLoading(false)
    }
  }

  const prompts = SAMPLE_PROMPTS[persona] || []

  return (
    <>
      {/* Floating button */}
      <button
        onClick={() => setOpen((o) => !o)}
        className="fixed bottom-6 right-6 z-50 bg-brand hover:bg-brand-dark text-white rounded-full p-3.5 shadow-xl transition-all"
        title="Open AI Assistant"
      >
        {open ? <X className="w-5 h-5" /> : <MessageSquare className="w-5 h-5" />}
      </button>

      {/* Panel */}
      {open && (
        <div className="fixed bottom-20 right-6 z-50 w-96 max-h-[600px] flex flex-col bg-surface-card border border-surface-border rounded-2xl shadow-2xl overflow-hidden">
          {/* Header */}
          <div className="flex items-center justify-between px-4 py-3 bg-brand/10 border-b border-surface-border">
            <div className="flex items-center gap-2">
              <Bot className="w-4 h-4 text-brand-light" />
              <span className="text-sm font-semibold text-white">IIAA Assistant</span>
              <span className="text-xs text-gray-500 capitalize">({persona})</span>
            </div>
            <div className="flex items-center gap-1">
              <button
                onClick={newChat}
                title="New chat"
                className="text-gray-500 hover:text-white p-1 rounded hover:bg-white/5 transition-colors"
              >
                <RotateCcw className="w-3.5 h-3.5" />
              </button>
              <button onClick={() => setOpen(false)} className="text-gray-500 hover:text-white p-1 rounded hover:bg-white/5 transition-colors">
                <ChevronDown className="w-4 h-4" />
              </button>
            </div>
          </div>

          {/* Messages */}
          <div className="flex-1 overflow-y-auto p-4 space-y-3 min-h-0">
            {messages.length === 0 && (
              <div className="space-y-2">
                <p className="text-xs text-gray-500 text-center">Try a sample question:</p>
                {prompts.map((p, i) => (
                  <button
                    key={i}
                    onClick={() => send(p)}
                    className="w-full text-left text-xs text-gray-400 bg-surface-hover hover:bg-brand/10 hover:text-brand-light border border-surface-border rounded-lg px-3 py-2 transition-colors"
                  >
                    {p}
                  </button>
                ))}
              </div>
            )}
            {messages.map((m, i) => (
              <div key={i} className={clsx('flex gap-2', m.role === 'user' ? 'justify-end' : 'justify-start')}>
                {m.role === 'assistant' && (
                  <div className="w-6 h-6 rounded-full bg-brand/20 flex items-center justify-center shrink-0 mt-0.5">
                    <Bot className="w-3 h-3 text-brand-light" />
                  </div>
                )}
                <div
                  className={clsx(
                    'max-w-[85%] rounded-xl px-3 py-2 text-xs leading-relaxed',
                    m.role === 'user'
                      ? 'bg-brand/20 text-white ml-6'
                      : 'bg-surface-hover text-gray-200',
                  )}
                >
                  {m.role === 'assistant'
                    ? <ReactMarkdown className="prose prose-invert prose-xs max-w-none">{m.content}</ReactMarkdown>
                    : m.content
                  }
                </div>
                {m.role === 'user' && (
                  <div className="w-6 h-6 rounded-full bg-surface-border flex items-center justify-center shrink-0 mt-0.5">
                    <User className="w-3 h-3 text-gray-400" />
                  </div>
                )}
              </div>
            ))}
            {loading && (
              <div className="flex gap-2 items-center">
                <div className="w-6 h-6 rounded-full bg-brand/20 flex items-center justify-center shrink-0">
                  <Bot className="w-3 h-3 text-brand-light" />
                </div>
                <div className="bg-surface-hover rounded-xl px-3 py-2">
                  <div className="flex gap-1">
                    {[0,1,2].map((i) => (
                      <div
                        key={i}
                        className="w-1.5 h-1.5 bg-brand-light rounded-full animate-bounce"
                        style={{ animationDelay: `${i * 0.15}s` }}
                      />
                    ))}
                  </div>
                </div>
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          {/* Input */}
          <div className="border-t border-surface-border p-3 flex gap-2">
            <input
              className="flex-1 bg-surface-hover border border-surface-border rounded-lg px-3 py-2 text-xs text-white placeholder-gray-600 focus:outline-none focus:border-brand"
              placeholder="Ask about your infrastructure…"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && send()}
            />
            <button
              onClick={() => send()}
              disabled={!input.trim() || loading}
              className="bg-brand hover:bg-brand-dark disabled:opacity-40 text-white rounded-lg px-3 py-2 transition-colors"
            >
              <Send className="w-3 h-3" />
            </button>
          </div>
        </div>
      )}
    </>
  )
}
