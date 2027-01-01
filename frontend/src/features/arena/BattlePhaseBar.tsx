import { Check } from 'lucide-react'
import type { DealStatus, SimulationPhase } from '../../types/api'

type StepState = 'done' | 'active' | 'next' | 'upcoming' | 'skipped'

const ORDER: SimulationPhase[] = [
  'PITCH_BATTLE',
  'PITCH_SCORING',
  'RETRY',
  'DEAL',
  'DEAL_SCORING',
  'COMPLETED',
]

// The references' segmented battle-flow bar, driven entirely by the real
// `current_phase` + `deal_status` — the negotiation segment is marked
// skipped (not hidden) when the backend says the deal was never offered
// or was passed over, so the bar never implies a step that can't happen.
export function BattlePhaseBar({
  phase,
  dealStatus,
}: {
  phase: SimulationPhase
  dealStatus: DealStatus
}) {
  const position = ORDER.indexOf(phase)
  const dealReachable = dealStatus === 'AVAILABLE' || dealStatus === 'COMPLETED'

  function stateFor(steps: SimulationPhase[], options?: { reachable?: boolean }): StepState {
    if (options?.reachable === false) return 'skipped'
    const first = ORDER.indexOf(steps[0])
    const last = ORDER.indexOf(steps[steps.length - 1])
    if (position > last) return 'done'
    if (position >= first) return 'active'
    if (first === position + 1 || (steps[0] === 'DEAL' && phase === 'RETRY')) return 'next'
    return 'upcoming'
  }

  const steps: { label: string; state: StepState }[] = [
    { label: 'Pitch battle', state: stateFor(['PITCH_BATTLE']) },
    { label: 'Scorecard', state: stateFor(['PITCH_SCORING', 'RETRY']) },
    {
      label: 'Negotiation',
      state: stateFor(['DEAL', 'DEAL_SCORING'], { reachable: dealReachable }),
    },
    { label: 'Final report', state: stateFor(['COMPLETED']) },
  ]

  return (
    <ol className="flex flex-wrap gap-2" aria-label="Battle progress">
      {steps.map((step) => (
        <li
          key={step.label}
          aria-current={step.state === 'active' ? 'step' : undefined}
          className={`flex flex-1 items-center justify-center gap-2 rounded-md border px-3 py-2.5 text-xs font-semibold transition-colors sm:text-sm ${
            step.state === 'active'
              ? 'border-red-500 bg-red-500/12 text-text-primary shadow-[0_0_22px_-8px_var(--pf-red-glow)]'
              : step.state === 'done'
                ? 'border-border-subtle bg-surface/70 text-text-secondary'
                : step.state === 'skipped'
                  ? 'border-border-subtle bg-surface/30 text-text-tertiary line-through decoration-text-tertiary/50'
                  : 'border-border-subtle bg-surface/40 text-text-tertiary'
          }`}
        >
          {step.state === 'done' && <Check size={14} className="text-success-500" />}
          <span className="truncate">{step.label}</span>
          {step.state === 'next' && (
            <span className="rounded bg-surface-3 px-1.5 py-0.5 text-[9px] tracking-[0.12em] text-text-secondary uppercase">
              Next
            </span>
          )}
        </li>
      ))}
    </ol>
  )
}
