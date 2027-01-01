import { useEffect, useState } from 'react'

export type ThinkingTask = 'analyzing' | 'next_question' | 'scoring' | 'deal' | 'finalizing'

const TASK_COPY: Record<ThinkingTask, (judgeName: string) => string> = {
  analyzing: (judge) => `${judge} is analyzing your answer…`,
  next_question: (judge) => `${judge} is preparing the next challenge…`,
  scoring: () => 'Reviewing your pitch under pressure…',
  deal: () => 'Considering your terms…',
  finalizing: () => 'The judge is evaluating the negotiation…',
}

const SLOW_DELAY_MS = 6000
const SLOW_COPY = 'This is taking a little longer than usual — hang tight.'

// One reusable "the judge is thinking" surface for every AI wait in the
// product (battle question, pitch scoring, retry feedback, deal response,
// finalize). Never a bare spinner — always task-aware copy, an aria-live
// announcement, and a restrained animation that respects
// prefers-reduced-motion.
export function ThinkingState({
  judgeName,
  task,
  portraitUrl,
}: {
  judgeName: string
  task: ThinkingTask
  portraitUrl?: string
}) {
  const [slow, setSlow] = useState(false)

  useEffect(() => {
    // This component is always mounted fresh when a wait begins (callers
    // render it conditionally on `isPending`), so a plain timer is enough
    // — no need to reset `slow` on `task` changing under an existing mount.
    const timer = setTimeout(() => setSlow(true), SLOW_DELAY_MS)
    return () => clearTimeout(timer)
  }, [task])

  const copy = slow ? SLOW_COPY : TASK_COPY[task](judgeName)

  return (
    <div className="relative flex items-center gap-4 overflow-hidden rounded-md border border-red-500/25 bg-red-500/[0.05] p-4">
      <div
        aria-hidden
        className="absolute inset-0"
        style={{
          background: 'radial-gradient(18rem 8rem at 12% 50%, var(--pf-red-glow-soft), transparent 70%)',
        }}
      />
      {portraitUrl && (
        <img
          src={portraitUrl}
          alt=""
          aria-hidden
          className="relative h-12 w-12 shrink-0 rounded-full object-cover ring-1 ring-red-500/30"
        />
      )}
      <div className="relative flex flex-col gap-2">
        <div className="flex items-center gap-1.5" aria-hidden>
          {[0, 1, 2].map((i) => (
            <span
              key={i}
              className="h-1.5 w-8 rounded-full bg-red-500/30 motion-safe:animate-pulse"
              style={{ animationDelay: `${i * 220}ms` }}
            />
          ))}
        </div>
        <p aria-live="polite" className="text-sm text-text-secondary">
          {copy}
        </p>
      </div>
    </div>
  )
}
