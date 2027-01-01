export function LoadingState({ label = 'Loading…' }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-3 py-10 text-text-secondary">
      <span className="relative flex h-5 w-5 shrink-0">
        <span className="absolute inset-0 rounded-full border-2 border-border-default" />
        <span className="absolute inset-0 animate-spin rounded-full border-2 border-transparent border-t-red-500" />
      </span>
      <span className="text-sm">{label}</span>
    </div>
  )
}
