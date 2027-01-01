import { Check } from 'lucide-react'
import type { ReactNode } from 'react'
import { Card } from './Card'

export interface ChecklistItem {
  label: string
  done: boolean
}

export interface BriefDetail {
  icon: ReactNode
  label: string
  value: string
}

// Right-side (desktop) / below-content (mobile) brief panel reused across
// the setup wizard, matching reference 03's "BATTLE BRIEF": an uppercase
// title with side microcopy, icon/label/value detail rows, and a
// readiness checklist derived from real wizard state (never a score).
export function BattleBrief({
  checklist,
  details,
  children,
}: {
  checklist?: ChecklistItem[]
  details?: BriefDetail[]
  children?: ReactNode
}) {
  return (
    <Card className="flex flex-col gap-5 lg:sticky lg:top-24">
      <div className="flex items-start justify-between gap-4">
        <h2 className="font-display text-sm font-bold tracking-[0.16em] text-text-primary uppercase">
          Battle Brief
        </h2>
        <p className="pf-meta text-right leading-relaxed">
          Same idea.
          <br />
          Sharper you.
        </p>
      </div>

      {details && details.length > 0 && (
        <dl className="flex flex-col gap-3.5">
          {details.map((detail) => (
            <div key={detail.label} className="flex items-center gap-3">
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-border-subtle bg-surface-2 text-text-tertiary">
                {detail.icon}
              </span>
              <div className="min-w-0">
                <dt className="pf-meta">{detail.label}</dt>
                <dd className="truncate text-sm font-medium text-text-primary">{detail.value}</dd>
              </div>
            </div>
          ))}
        </dl>
      )}

      {checklist && checklist.length > 0 && (
        <div className={details && details.length > 0 ? 'border-t border-border-subtle pt-5' : ''}>
          <p className="pf-meta mb-3">Readiness</p>
          <ul className="flex flex-col gap-2.5">
            {checklist.map((item) => (
              <li key={item.label} className="flex items-center gap-2.5 text-sm">
                <span
                  aria-hidden
                  className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full border transition-colors ${
                    item.done
                      ? 'border-success-500/50 bg-success-500/15 text-success-500'
                      : 'border-border-default text-transparent'
                  }`}
                >
                  <Check size={11} strokeWidth={3} />
                </span>
                <span className={item.done ? 'text-text-primary' : 'text-text-secondary'}>
                  {item.label}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {children}
    </Card>
  )
}
