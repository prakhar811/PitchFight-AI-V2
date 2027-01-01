import { motion } from 'framer-motion'
import type { ReactNode } from 'react'

// Matches the references' screen headers: a small red uppercase eyebrow,
// an oversized display H1 with tight leading, a secondary subtitle, and
// an optional right-aligned action.
export function PageHeader({
  eyebrow,
  title,
  subtitle,
  action,
  className = '',
}: {
  eyebrow?: string
  title: ReactNode
  subtitle?: ReactNode
  action?: ReactNode
  className?: string
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, ease: 'easeOut' }}
      className={`mb-8 flex flex-wrap items-end justify-between gap-4 ${className}`}
    >
      <div className="min-w-0">
        {eyebrow && <p className="pf-eyebrow pf-eyebrow-red mb-2.5">{eyebrow}</p>}
        <h1 className="pf-display text-(length:--pf-text-h1) text-text-primary">{title}</h1>
        {subtitle && (
          <p className="mt-3 max-w-2xl text-base text-text-secondary sm:text-lg">{subtitle}</p>
        )}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </motion.div>
  )
}
