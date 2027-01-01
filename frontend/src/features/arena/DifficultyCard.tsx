import { motion } from 'framer-motion'
import { BarChart3, Flame, Signal } from 'lucide-react'
import { DIFFICULTY_DESCRIPTION, DIFFICULTY_LABEL } from '../../lib/judgeAssets'
import type { Difficulty } from '../../types/api'

const ICONS: Record<Difficulty, typeof Signal> = {
  PRACTICE: Signal,
  JUDGE: BarChart3,
  INVESTOR: Flame,
}

export function DifficultyCard({
  difficulty,
  selected,
  onSelect,
}: {
  difficulty: Difficulty
  selected: boolean
  onSelect: () => void
}) {
  const Icon = ICONS[difficulty]

  return (
    <motion.button
      type="button"
      role="radio"
      aria-checked={selected}
      onClick={onSelect}
      whileTap={{ scale: 0.99 }}
      className={`flex flex-1 items-start gap-3.5 rounded-md border p-4 text-left transition-all duration-200 ${
        selected
          ? 'pf-selected border-red-500 bg-surface'
          : 'border-border-subtle bg-surface hover:border-border-strong hover:bg-surface-2'
      }`}
    >
      <span
        className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-md border transition-colors ${
          selected
            ? 'border-red-500/40 bg-red-500/15 text-red-500'
            : 'border-border-subtle bg-surface-2 text-text-tertiary'
        }`}
      >
        <Icon size={18} />
      </span>
      <span className="min-w-0">
        <span className="block text-sm font-bold text-text-primary">
          {DIFFICULTY_LABEL[difficulty]}
        </span>
        <span className="mt-1 block text-xs leading-relaxed text-text-secondary">
          {DIFFICULTY_DESCRIPTION[difficulty]}
        </span>
      </span>
    </motion.button>
  )
}
