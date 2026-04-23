export default function LoadingSpinner({ text = 'Loading...' }) {
  return (
    <div className="flex items-center justify-center h-48 gap-3 text-gray-500">
      <div className="w-5 h-5 border-2 border-brand border-t-transparent rounded-full animate-spin" />
      <span className="text-sm">{text}</span>
    </div>
  )
}
