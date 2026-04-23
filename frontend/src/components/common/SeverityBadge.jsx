import clsx from 'clsx'

const SEV = {
  critical: 'badge-critical',
  high:     'badge-high',
  medium:   'badge-medium',
  low:      'badge-low',
  info:     'badge-info',
  pass:     'bg-green-900/40 text-green-400 border border-green-800',
  fail:     'badge-critical',
  warn:     'badge-medium',
}

export default function SeverityBadge({ value, className }) {
  const key = (value || '').toLowerCase()
  return (
    <span className={clsx('text-xs px-2 py-0.5 rounded font-medium', SEV[key] || SEV.info, className)}>
      {value}
    </span>
  )
}
