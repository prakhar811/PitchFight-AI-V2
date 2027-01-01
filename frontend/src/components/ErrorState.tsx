import { AlertTriangle } from 'lucide-react'
import { isApiError } from '../lib/apiError'
import { Button } from './Button'

// Per-screen error surface. Never renders a raw HTTP status — when a
// caller passes `fallbackMessage`, it always wins over the raw error text
// (that's how screens override 503/504/404 with product-native copy per
// docs/Design/FRONTEND_V2_DESIGN_SYSTEM.md's API-client requirements).
// With no override, a real ApiError's own message is shown as-is (the
// backend already writes safe, user-facing strings — see
// backend/app/api/errors.py), falling back to a generic message otherwise.
export function ErrorState({
  error,
  fallbackMessage,
  onRetry,
}: {
  error: unknown
  fallbackMessage?: string
  onRetry?: () => void
}) {
  const message =
    fallbackMessage ?? (isApiError(error) ? error.message : 'Something went wrong. Please try again.')

  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-4 rounded-md border border-red-500/35 bg-red-500/[0.06] p-5"
    >
      <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md border border-red-500/30 bg-red-500/10 text-red-400">
        <AlertTriangle size={18} />
      </span>
      <p className="min-w-[12rem] flex-1 text-sm leading-relaxed text-text-primary">{message}</p>
      {onRetry && (
        <Button variant="secondary" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  )
}
