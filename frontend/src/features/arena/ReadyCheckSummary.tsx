import { BarChart3, MessageSquare, Swords } from 'lucide-react'
import type { ReactNode } from 'react'
import { Card } from '../../components/Card'
import {
  DIFFICULTY_DESCRIPTION,
  DIFFICULTY_LABEL,
  JUDGE_DISPLAY_NAME,
  JUDGE_FOCUS_TAGS,
  judgeAssetUrl,
  type JudgePersonaType,
} from '../../lib/judgeAssets'
import type { Difficulty, PitchCreate } from '../../types/api'

// Real MAX_BATTLE_ROUNDS from simulation_workflow_service.py — never the
// mockup's fabricated "4 rounds".
const BATTLE_ROUNDS = 6

export function ReadyCheckSummary({
  pitch,
  personaType,
  difficulty,
}: {
  pitch: PitchCreate
  personaType: JudgePersonaType
  difficulty: Difficulty
}) {
  const focusTags = JUDGE_FOCUS_TAGS[personaType] ?? []

  return (
    <div className="flex flex-col gap-6">
      {/* ---------------------- cinematic judge strip --------------------- */}
      <div className="relative overflow-hidden rounded-lg border border-border-subtle">
        <img
          src={judgeAssetUrl(personaType, 'standing')}
          alt={JUDGE_DISPLAY_NAME[personaType]}
          className="h-[260px] w-full object-cover object-[center_22%] sm:h-[340px]"
        />
        <div
          aria-hidden
          className="absolute inset-0"
          style={{
            background:
              'radial-gradient(34rem 18rem at 78% 0%, rgba(229,52,43,0.28), transparent 62%),' +
              'linear-gradient(90deg, rgba(8,8,10,0.94) 8%, rgba(8,8,10,0.55) 55%, rgba(8,8,10,0.25) 100%),' +
              'linear-gradient(0deg, rgba(8,8,10,0.92) 0%, transparent 55%)',
          }}
        />
        <div className="absolute inset-0 flex flex-col justify-end p-6 sm:p-9">
          <p className="pf-eyebrow pf-eyebrow-red mb-2.5">Your opponent</p>
          <h2 className="pf-display text-3xl text-text-primary sm:text-5xl">
            {JUDGE_DISPLAY_NAME[personaType]}
          </h2>
          <div className="mt-4 flex flex-wrap gap-1.5">
            {focusTags.map((tag) => (
              <span
                key={tag}
                className="rounded border border-red-500/40 bg-red-500/10 px-2 py-1 text-[10px] font-semibold tracking-[0.1em] text-red-400 uppercase"
              >
                {tag}
              </span>
            ))}
          </div>
        </div>
      </div>

      {/* ------------------------------- facts ---------------------------- */}
      <div className="grid gap-4 sm:grid-cols-3">
        <FactTile
          icon={<BarChart3 size={17} />}
          label="Difficulty"
          value={DIFFICULTY_LABEL[difficulty]}
          hint={DIFFICULTY_DESCRIPTION[difficulty]}
        />
        <FactTile icon={<Swords size={17} />} label="Battle rounds" value={`${BATTLE_ROUNDS} rounds`} hint="Unscripted follow-ups throughout." />
        <FactTile icon={<MessageSquare size={17} />} label="Mode" value="Text" hint="Type your answers at your own pace." />
      </div>

      {/* --------------------------- pitch summary ------------------------ */}
      <Card padding="lg">
        <p className="pf-eyebrow mb-2.5">Your pitch</p>
        <h3 className="pf-display text-2xl text-text-primary">{pitch.startup_name}</h3>
        <dl className="mt-5 grid gap-4 sm:grid-cols-3">
          {[
            { label: 'Problem', value: pitch.problem },
            { label: 'Solution', value: pitch.solution },
            { label: 'Target users', value: pitch.target_users },
          ].map((row) => (
            <div key={row.label} className="border-l border-border-subtle pl-4">
              <dt className="pf-meta">{row.label}</dt>
              <dd className="mt-1.5 text-sm leading-relaxed text-text-secondary">{row.value}</dd>
            </div>
          ))}
        </dl>
      </Card>
    </div>
  )
}

function FactTile({
  icon,
  label,
  value,
  hint,
}: {
  icon: ReactNode
  label: string
  value: string
  hint: string
}) {
  return (
    <Card padding="sm" className="flex gap-3.5">
      <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md border border-border-subtle bg-surface-2 text-text-tertiary">
        {icon}
      </span>
      <div className="min-w-0">
        <p className="pf-meta">{label}</p>
        <p className="mt-0.5 text-sm font-semibold text-text-primary">{value}</p>
        <p className="mt-1 text-xs leading-relaxed text-text-tertiary">{hint}</p>
      </div>
    </Card>
  )
}
