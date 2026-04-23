import clsx from 'clsx'

export default function MetricCard({ title, value, sub, trend, icon: Icon, color = 'brand', className, action }) {
  const colorMap = {
    brand:   'text-brand-light',
    success: 'text-success',
    warning: 'text-warning',
    danger:  'text-danger',
    info:    'text-info',
  }
  return (
    <div className={clsx(
      'bg-surface-card border border-surface-border rounded-xl p-4 flex flex-col',
      action && 'hover:border-gray-600 transition-colors',
      className,
    )}>
      <div className="flex items-start justify-between flex-1">
        <div className="min-w-0">
          <p className="text-xs text-gray-500 uppercase tracking-wider mb-1">{title}</p>
          <p className={clsx('text-2xl font-bold', colorMap[color] || colorMap.brand)}>{value}</p>
          {sub && <p className="text-xs text-gray-500 mt-1">{sub}</p>}
          {trend != null && (
            <p className={clsx('text-xs mt-1', trend >= 0 ? 'text-red-400' : 'text-success')}>
              {trend >= 0 ? '↑' : '↓'} {Math.abs(trend).toFixed(1)}% vs last month
            </p>
          )}
        </div>
        {Icon && (
          <div className={clsx('p-2 rounded-lg bg-surface-hover', colorMap[color])}>
            <Icon className="w-5 h-5" />
          </div>
        )}
      </div>
      {action && (
        <button
          onClick={action.onClick}
          className="mt-3 pt-2.5 border-t border-surface-border text-xs text-gray-500 hover:text-brand-light transition-colors flex items-center gap-1 w-full"
        >
          {action.label}
          <span className="ml-auto">→</span>
        </button>
      )}
    </div>
  )
}
