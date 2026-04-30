import { useState, useRef, useEffect } from 'react'
import { Send, Bot, User, RotateCcw, Sparkles, Lock, Copy, Check } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import { queryApi } from '../services/api'
import useStore from '../store'
import clsx from 'clsx'

// ── Code block with copy button ───────────────────────────────────────────────
function CodeBlock({ children, className }) {
  const [copied, setCopied] = useState(false)
  const code = String(children).replace(/\n$/, '')
  const isBlock = code.includes('\n') || (className || '').includes('language-')

  const copy = () => {
    navigator.clipboard.writeText(code)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  if (!isBlock) {
    return (
      <code className="bg-black/40 text-green-400 font-mono text-[11px] px-1.5 py-0.5 rounded border border-white/10">
        {code}
      </code>
    )
  }

  return (
    <div className="relative my-3 rounded-lg overflow-hidden border border-white/10">
      <div className="flex items-center justify-between px-3 py-1.5 bg-black/50 border-b border-white/10">
        <span className="text-[10px] text-gray-500 font-mono uppercase tracking-wider">
          {(className || '').replace('language-', '') || 'code'}
        </span>
        <button
          onClick={copy}
          className="flex items-center gap-1 text-[10px] text-gray-500 hover:text-white transition-colors"
        >
          {copied ? <Check className="w-3 h-3 text-green-400" /> : <Copy className="w-3 h-3" />}
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre className="bg-black/40 px-4 py-3 overflow-x-auto">
        <code className="text-green-400 font-mono text-[11px] leading-relaxed whitespace-pre">
          {code}
        </code>
      </pre>
    </div>
  )
}

// ── Markdown renderer with proper spacing ─────────────────────────────────────
function AIMessage({ content }) {
  return (
    <ReactMarkdown
      className="text-sm text-gray-200 leading-relaxed"
      components={{
        // Paragraphs — breathing room between them
        p: ({ children }) => <p className="mb-3 last:mb-0">{children}</p>,
        // Headings
        h1: ({ children }) => <h1 className="text-base font-bold text-white mt-4 mb-2 first:mt-0">{children}</h1>,
        h2: ({ children }) => <h2 className="text-sm font-semibold text-white mt-4 mb-2 first:mt-0">{children}</h2>,
        h3: ({ children }) => <h3 className="text-sm font-medium text-brand-light mt-3 mb-1.5 first:mt-0">{children}</h3>,
        // Lists
        ul: ({ children }) => <ul className="mb-3 space-y-1 pl-4">{children}</ul>,
        ol: ({ children }) => <ol className="mb-3 space-y-1 pl-4 list-decimal">{children}</ol>,
        li: ({ children }) => (
          <li className="text-sm text-gray-300 flex gap-2 before:content-['•'] before:text-brand-light before:shrink-0">
            <span>{children}</span>
          </li>
        ),
        // Bold / italic
        strong: ({ children }) => <strong className="font-semibold text-white">{children}</strong>,
        em:     ({ children }) => <em className="text-gray-300 not-italic font-medium">{children}</em>,
        // Code
        code: ({ className, children }) => (
          <CodeBlock className={className}>{children}</CodeBlock>
        ),
        pre: ({ children }) => <>{children}</>,
        // Horizontal rule
        hr: () => <hr className="my-4 border-surface-border" />,
        // Tables
        table: ({ children }) => (
          <div className="my-3 overflow-x-auto rounded-lg border border-surface-border">
            <table className="w-full text-xs">{children}</table>
          </div>
        ),
        thead: ({ children }) => <thead className="bg-surface text-gray-400">{children}</thead>,
        tbody: ({ children }) => <tbody className="divide-y divide-surface-border">{children}</tbody>,
        th: ({ children }) => <th className="px-3 py-2 text-left font-medium">{children}</th>,
        td: ({ children }) => <td className="px-3 py-2 text-gray-300">{children}</td>,
        // Blockquote
        blockquote: ({ children }) => (
          <blockquote className="my-3 pl-3 border-l-2 border-brand text-gray-400 italic">
            {children}
          </blockquote>
        ),
      }}
    >
      {content}
    </ReactMarkdown>
  )
}

const SAMPLE_PROMPTS = {
  executive: [
    'What is our projected cloud spend for the next 6 months?',
    'Break down identified savings by category (managed scaling, storage, network, etc).',
    'Which game title has the highest cost per active player?',
    'How much can we save from cross-region egress consolidation and idle load balancers?',
    'What would a BigQuery flat-rate commitment save us vs current on-demand spend?',
    'Summarise our top 3 security risks and their business impact.',
  ],
  techlead: [
    'List all resources with CPU < 20% that are right-size candidates.',
    'Which Cloud SQL instances are oversized based on CPU/memory/connections?',
    'Show GKE clusters approaching EOL and migration effort.',
    'Which Memorystore Redis instances are over-provisioned for their workload?',
    'Which BigQuery datasets should move from on-demand to slot reservations?',
    'Summarise the effort required to reach 90% CIS pass rate.',
  ],
  devops: [
    'Which Cloud SQL instances have public IP enabled and how do I disable it?',
    'Which Memorystore caches are over-provisioned? Give me the resize commands.',
    'List idle load balancers and unused static IPs we can delete.',
    'Which buckets should move from STANDARD to COLDLINE based on last access?',
    'Which orphan persistent disks should I snapshot-and-delete?',
    'Which GKE node pools are oversized and need autoscaling enabled?',
  ],
}

const ROLE_SCOPE = {
  executive: 'Full access: cost trends, security posture, strategic recommendations.',
  techlead:  'Full access: infrastructure health, security compliance, sprint planning.',
  devops:    'Infrastructure scope: resource optimisation, security fixes, CLI guidance. Org-level financials are restricted.',
}

const ROLE_COLORS = {
  executive: 'text-blue-400 bg-blue-500/10 border-blue-500/20',
  techlead:  'text-amber-400 bg-amber-500/10 border-amber-500/20',
  devops:    'text-green-400 bg-green-500/10 border-green-500/20',
}

export default function AIAssist() {
  const [messages, setMessages] = useState([])
  const [input, setInput]       = useState('')
  const [loading, setLoading]   = useState(false)
  const persona  = useStore((s) => s.user?.role) || 'devops'
  const bottomRef = useRef(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const newChat = () => { setMessages([]); setInput('') }

  const send = async (text) => {
    const q = (text || input).trim()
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
      setMessages((m) => [...m, { role: 'assistant', content: 'Error contacting AI service. Please try again.' }])
    } finally {
      setLoading(false)
    }
  }

  const prompts = SAMPLE_PROMPTS[persona] || []

  return (
    <div className="flex flex-col h-full max-h-[calc(100vh-120px)]">
      {/* Header */}
      <div className="flex items-center justify-between mb-4">
        <div>
          <h1 className="text-lg font-semibold text-white flex items-center gap-2">
            <Sparkles className="w-5 h-5 text-brand-light" />
            AI Assist
          </h1>
          <p className="text-xs text-gray-500 mt-0.5">Powered by Gemini Pro with infrastructure context caching</p>
        </div>
        <button
          onClick={newChat}
          className="flex items-center gap-1.5 text-xs text-gray-500 hover:text-white px-3 py-1.5 rounded-lg border border-surface-border hover:bg-surface-hover transition-colors"
        >
          <RotateCcw className="w-3 h-3" /> New chat
        </button>
      </div>

      {/* Scope badge */}
      <div className={clsx('flex items-start gap-2 px-3 py-2 rounded-lg border text-xs mb-4', ROLE_COLORS[persona])}>
        {persona === 'devops' ? <Lock className="w-3.5 h-3.5 shrink-0 mt-0.5" /> : <Bot className="w-3.5 h-3.5 shrink-0 mt-0.5" />}
        <span>{ROLE_SCOPE[persona]}</span>
      </div>

      {/* Chat area */}
      <div className="flex-1 overflow-y-auto bg-surface-card border border-surface-border rounded-xl p-4 space-y-4 min-h-0">
        {messages.length === 0 ? (
          <div className="space-y-3">
            <p className="text-xs text-gray-500 text-center py-2">Ask me anything about your infrastructure:</p>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
              {prompts.map((p, i) => (
                <button
                  key={i}
                  onClick={() => send(p)}
                  className="text-left text-xs text-gray-400 bg-surface hover:bg-brand/10 hover:text-brand-light border border-surface-border hover:border-brand/30 rounded-lg px-3 py-2.5 transition-colors leading-relaxed"
                >
                  {p}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m, i) => (
            <div key={i} className={clsx('flex gap-3', m.role === 'user' ? 'justify-end' : 'justify-start')}>
              {m.role === 'assistant' && (
                <div className="w-7 h-7 rounded-full bg-brand/20 flex items-center justify-center shrink-0 mt-0.5">
                  <Bot className="w-3.5 h-3.5 text-brand-light" />
                </div>
              )}
              <div className={clsx(
                'max-w-[82%] rounded-xl px-4 py-3 text-sm leading-relaxed',
                m.role === 'user'
                  ? 'bg-brand/20 text-white'
                  : 'bg-surface border border-surface-border',
              )}>
                {m.role === 'assistant' ? <AIMessage content={m.content} /> : m.content}
              </div>
              {m.role === 'user' && (
                <div className="w-7 h-7 rounded-full bg-surface-border flex items-center justify-center shrink-0 mt-0.5">
                  <User className="w-3.5 h-3.5 text-gray-400" />
                </div>
              )}
            </div>
          ))
        )}
        {loading && (
          <div className="flex gap-3 items-start">
            <div className="w-7 h-7 rounded-full bg-brand/20 flex items-center justify-center shrink-0">
              <Bot className="w-3.5 h-3.5 text-brand-light" />
            </div>
            <div className="bg-surface border border-surface-border rounded-xl px-4 py-3">
              <div className="flex gap-1.5">
                {[0, 1, 2].map((i) => (
                  <div key={i} className="w-1.5 h-1.5 bg-brand-light rounded-full animate-bounce"
                    style={{ animationDelay: `${i * 0.15}s` }} />
                ))}
              </div>
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <div className="mt-3 flex gap-2">
        <input
          className="flex-1 bg-surface-card border border-surface-border rounded-xl px-4 py-3 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-brand focus:ring-1 focus:ring-brand/30 transition-colors"
          placeholder={`Ask about ${persona === 'devops' ? 'infrastructure optimisation, security fixes, CLI commands…' : 'costs, security, recommendations…'}`}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && !e.shiftKey && send()}
        />
        <button
          onClick={() => send()}
          disabled={!input.trim() || loading}
          className="bg-brand hover:bg-brand-dark disabled:opacity-40 text-white rounded-xl px-4 py-3 transition-colors"
        >
          <Send className="w-4 h-4" />
        </button>
      </div>
      <p className="text-[10px] text-gray-700 text-center mt-2">
        AI responses are based on live infrastructure context. Verify CLI commands before running in production.
      </p>
    </div>
  )
}
