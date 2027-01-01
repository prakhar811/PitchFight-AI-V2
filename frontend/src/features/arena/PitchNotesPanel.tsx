import { ClipboardCheck, Navigation, Sparkles, Users } from 'lucide-react'
import type { ReactNode } from 'react'
import type { PitchSnapshot } from '../../types/api'

// Compact, read-only — sourced from the simulation's immutable
// pitch_snapshot (not the live, possibly-since-edited Pitch row), and
// deliberately not all 8 fields per the screen map's "avoid clutter" note.
export function PitchNotesPanel({ pitch }: { pitch: PitchSnapshot }) {
  const rows: { label: string; value: string | null | undefined; icon: ReactNode }[] = [
    { label: 'Problem', value: pitch.problem, icon: <ClipboardCheck size={15} /> },
    { label: 'Audience', value: pitch.target_users, icon: <Users size={15} /> },
    { label: 'Why AI', value: pitch.why_ai, icon: <Sparkles size={15} /> },
    { label: 'The ask', value: pitch.ask, icon: <Navigation size={15} /> },
  ]
  const visible = rows.filter((row) => row.value)

  return (
    <div>
      <h2 className="mb-4 font-display text-base font-bold tracking-tight text-text-primary">
        Your Pitch Notes
      </h2>
      <dl className="flex flex-col gap-4">
        {visible.map((row) => (
          <div key={row.label} className="flex gap-3">
            <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-border-subtle bg-surface-2 text-text-tertiary">
              {row.icon}
            </span>
            <div className="min-w-0">
              <dt className="text-sm font-semibold text-text-primary">{row.label}</dt>
              <dd className="mt-0.5 text-xs leading-relaxed text-text-secondary">{row.value}</dd>
            </div>
          </div>
        ))}
      </dl>
    </div>
  )
}
