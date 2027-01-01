import { Check } from 'lucide-react'
import { motion } from 'framer-motion'
import type { SetupStep } from '../stores/setupWizardStore'

const STEPS: { key: SetupStep; label: string }[] = [
  { key: 'pitch', label: 'Your pitch' },
  { key: 'judge', label: 'Choose judge' },
  { key: 'ready', label: 'Ready check' },
]

// Numbered circles + connecting rule, per reference 03-judge-selection:
// done = green check, active = red ring with glow, upcoming = muted.
export function SetupStepper({ current }: { current: SetupStep }) {
  const currentIndex = STEPS.findIndex((step) => step.key === current)

  return (
    <ol className="mb-9 flex items-center gap-3 sm:gap-5" aria-label="Setup progress">
      {STEPS.map((step, index) => {
        const status = index < currentIndex ? 'done' : index === currentIndex ? 'active' : 'upcoming'
        return (
          <li key={step.key} className="flex flex-1 items-center gap-3 sm:gap-5">
            <div className="flex shrink-0 items-center gap-3">
              <span
                aria-current={status === 'active' ? 'step' : undefined}
                className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full border text-sm font-bold transition-all duration-300 ${
                  status === 'done'
                    ? 'border-success-500/60 bg-success-500/10 text-success-500'
                    : status === 'active'
                      ? 'border-red-500 bg-red-500/10 text-red-500 shadow-[0_0_20px_-2px_var(--pf-red-glow)]'
                      : 'border-border-default text-text-tertiary'
                }`}
              >
                {status === 'done' ? <Check size={16} strokeWidth={3} /> : String(index + 1).padStart(2, '0')}
              </span>
              <span
                className={`hidden text-sm font-medium sm:inline ${
                  status === 'upcoming' ? 'text-text-tertiary' : 'text-text-primary'
                }`}
              >
                {step.label}
              </span>
            </div>
            {index < STEPS.length - 1 && (
              <div className="h-px flex-1 bg-border-subtle">
                <motion.div
                  className="h-px bg-red-500/70"
                  initial={false}
                  animate={{ width: index < currentIndex ? '100%' : '0%' }}
                  transition={{ duration: 0.35, ease: 'easeOut' }}
                />
              </div>
            )}
          </li>
        )
      })}
    </ol>
  )
}
