import { ChevronRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { JudgeAvatar } from '../../components/JudgeAvatar'
import { DIFFICULTY_LABEL, JUDGE_DISPLAY_NAME } from '../../lib/judgeAssets'
import type { JudgePersonaType } from '../../lib/judgeAssets'
import type { SimulationHistoryItem, SimulationStatus } from '../../types/api'
import { simulationRowHref } from './simulationRouting'
import { formatDate } from './conversationLabels'

const STATUS_STYLES: Record<SimulationStatus, string> = {
  ACTIVE: 'border-red-500/40 bg-red-500/10 text-red-400',
  COMPLETED: 'border-success-500/35 bg-success-500/10 text-success-500',
  ABANDONED: 'border-border-default bg-surface-2 text-text-tertiary',
  FAILED: 'border-warning-500/35 bg-warning-500/10 text-warning-500',
}

export function SimulationRow({ item }: { item: SimulationHistoryItem }) {
  const personaType = item.persona_type as JudgePersonaType

  return (
    <Link to={simulationRowHref(item)} className="group block">
      <div className="pf-panel pf-panel-hover flex items-center gap-4 p-4">
        <JudgeAvatar personaType={personaType} size={52} />

        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <p className="truncate font-semibold text-text-primary">
              {item.startup_name ?? 'Untitled pitch'}
            </p>
            <span
              className={`rounded border px-1.5 py-0.5 text-[9px] font-bold tracking-[0.1em] uppercase ${STATUS_STYLES[item.status]}`}
            >
              {item.status}
            </span>
          </div>
          <p className="mt-1 truncate text-sm text-text-secondary">
            {JUDGE_DISPLAY_NAME[personaType] ?? item.persona_type}{' '}
            <span className="text-text-tertiary">·</span> {DIFFICULTY_LABEL[item.difficulty]}
          </p>
          <p className="pf-meta mt-1.5">
            {formatDate(item.started_at)}
            {item.completed_at ? ` — ${formatDate(item.completed_at)}` : ''}
          </p>
        </div>

        {item.final_score !== null ? (
          <div className="shrink-0 text-right">
            <p className="font-display text-3xl leading-none font-black text-text-primary">
              {Math.round(Number(item.final_score))}
            </p>
            <p className="pf-meta mt-1">Final</p>
          </div>
        ) : (
          <span className="pf-meta shrink-0 text-right max-sm:hidden">In progress</span>
        )}

        <ChevronRight
          size={18}
          className="shrink-0 text-text-tertiary transition-all duration-200 group-hover:translate-x-0.5 group-hover:text-red-500"
        />
      </div>
    </Link>
  )
}
