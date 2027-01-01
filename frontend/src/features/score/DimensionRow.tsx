import { motion } from 'framer-motion'
import type { CriterionResult } from '../../types/api'

// Matches reference 13's breakdown row: name | score + bar | reason and
// evidence. Bars use brand red across the board, as in the references —
// semantic green/amber stay reserved for labels and badges.
export function DimensionRow({
  label,
  result,
  index = 0,
}: {
  label: string
  result: CriterionResult
  index?: number
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, delay: index * 0.05 }}
      className="grid gap-3 border-b border-border-subtle py-4 last:border-b-0 sm:grid-cols-[minmax(0,10rem)_minmax(0,14rem)_1fr] sm:items-start sm:gap-5"
    >
      <p className="text-sm font-bold text-text-primary">{label}</p>

      <div>
        <p className="font-display text-lg leading-none font-black text-text-primary">
          {Math.round(result.score)}
          <span className="ml-1 text-sm font-bold text-text-tertiary">/ 100</span>
        </p>
        <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-surface-3">
          <motion.div
            className="h-full rounded-full bg-red-500"
            initial={{ width: 0 }}
            animate={{ width: `${Math.max(0, Math.min(100, result.score))}%` }}
            transition={{ duration: 0.65, delay: 0.1 + index * 0.05, ease: 'easeOut' }}
          />
        </div>
      </div>

      <div className="min-w-0">
        {result.reason && <p className="text-sm leading-relaxed text-text-primary">{result.reason}</p>}
        {result.evidence[0] && (
          <p className="mt-1 text-xs leading-relaxed text-text-tertiary">
            Evidence: &ldquo;{result.evidence[0]}&rdquo;
          </p>
        )}
      </div>
    </motion.div>
  )
}
