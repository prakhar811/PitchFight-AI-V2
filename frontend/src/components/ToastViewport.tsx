import { AnimatePresence, motion } from 'framer-motion'
import { useEffect } from 'react'
import { useToastStore } from '../stores/toastStore'

const AUTO_DISMISS_MS = 4000

export function ToastViewport() {
  const toasts = useToastStore((state) => state.toasts)
  const removeToast = useToastStore((state) => state.removeToast)

  return (
    <div
      className="pointer-events-none fixed bottom-4 left-1/2 z-50 flex w-full max-w-sm -translate-x-1/2 flex-col gap-2 px-4 sm:bottom-6 sm:left-auto sm:right-6 sm:translate-x-0"
      aria-live="polite"
    >
      <AnimatePresence>
        {toasts.map((toast) => (
          <ToastItem key={toast.id} id={toast.id} message={toast.message} variant={toast.variant} onDone={removeToast} />
        ))}
      </AnimatePresence>
    </div>
  )
}

function ToastItem({
  id,
  message,
  variant,
  onDone,
}: {
  id: string
  message: string
  variant: 'success' | 'error'
  onDone: (id: string) => void
}) {
  useEffect(() => {
    const timer = setTimeout(() => onDone(id), AUTO_DISMISS_MS)
    return () => clearTimeout(timer)
  }, [id, onDone])

  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: 8 }}
      transition={{ duration: 0.2 }}
      role="status"
      className={`pointer-events-auto rounded-md border px-4 py-3 text-sm shadow-lg backdrop-blur ${
        variant === 'success'
          ? 'border-success-500/40 bg-surface text-text-primary'
          : 'border-red-500/40 bg-surface text-text-primary'
      }`}
    >
      {message}
    </motion.div>
  )
}
