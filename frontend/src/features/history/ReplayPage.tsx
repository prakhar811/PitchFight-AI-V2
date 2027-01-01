import { Navigate, useParams } from 'react-router-dom'
import { Card } from '../../components/Card'
import { JudgeAvatar } from '../../components/JudgeAvatar'
import { ErrorState } from '../../components/ErrorState'
import { LoadingState } from '../../components/LoadingState'
import { PageHeader } from '../../components/PageHeader'
import { DIFFICULTY_LABEL, JUDGE_DISPLAY_NAME, judgeAssetUrl } from '../../lib/judgeAssets'
import type { JudgePersonaType } from '../../lib/judgeAssets'
import { useConversation, useScorecards, useSimulation } from '../simulation/api'
import { arenaPathForPhase } from '../simulation/simulationRouting'
import { eventTypeLabel, formatEventTime, phaseLabel } from '../simulation/conversationLabels'
import type { ConversationEventRead } from '../../types/api'

function groupByPhase(
  events: ConversationEventRead[],
): { phase: string | null; events: ConversationEventRead[] }[] {
  const groups: { phase: string | null; events: ConversationEventRead[] }[] = []
  for (const event of events) {
    const last = groups[groups.length - 1]
    if (last && last.phase === event.phase) {
      last.events.push(event)
    } else {
      groups.push({ phase: event.phase, events: [event] })
    }
  }
  return groups
}

export function ReplayPage() {
  const { simulationId = '' } = useParams()
  const simulation = useSimulation(simulationId)
  const conversation = useConversation(simulationId)
  const scorecards = useScorecards(simulationId)

  if (simulation.isLoading) return <LoadingState label="Loading replay…" />
  if (simulation.error) return <ErrorState error={simulation.error} />
  if (!simulation.data) return null

  // A still-active simulation has no finished story to replay — send the
  // user back into the live session instead of a misleadingly "done" view.
  if (simulation.data.status === 'ACTIVE') {
    return <Navigate to={arenaPathForPhase(simulationId, simulation.data.current_phase)} replace />
  }

  const personaType = (simulation.data.persona_type ?? 'skeptical_vc') as JudgePersonaType
  const judgeName = JUDGE_DISPLAY_NAME[personaType] ?? 'The Judge'
  const groups = groupByPhase(conversation.data?.events ?? [])
  const finalScorecard = scorecards.data?.final

  return (
    <div>
      <PageHeader
        eyebrow="Pitch History / Replay"
        title={simulation.data.pitch_snapshot.startup_name}
        subtitle={`${judgeName} · ${DIFFICULTY_LABEL[simulation.data.difficulty]} · ${simulation.data.status}`}
      />

      {finalScorecard && (
        <div className="relative mb-7 overflow-hidden rounded-lg border border-border-subtle">
          <img
            src={judgeAssetUrl(personaType, 'verdict')}
            alt=""
            aria-hidden
            className="absolute inset-y-0 right-0 h-full w-1/2 object-cover object-top opacity-30 grayscale"
          />
          <div
            aria-hidden
            className="absolute inset-0"
            style={{
              background:
                'linear-gradient(90deg, var(--pf-bg-surface) 45%, rgba(20,20,22,0.7) 75%, rgba(20,20,22,0.3) 100%)',
            }}
          />
          <div className="relative flex flex-wrap items-center gap-6 p-7">
            <div>
              <p className="pf-meta">Final score</p>
              <p className="font-display text-5xl leading-none font-black text-text-primary">
                {Math.round(Number(finalScorecard.overall_score))}
                <span className="text-xl text-text-tertiary"> / 100</span>
              </p>
            </div>
            {finalScorecard.overall_label && (
              <>
                <div className="h-10 w-px bg-border-default max-sm:hidden" />
                <p className="font-display text-xl font-bold text-text-primary">
                  {finalScorecard.overall_label}
                </p>
              </>
            )}
          </div>
        </div>
      )}

      {conversation.isLoading && <LoadingState label="Loading conversation…" />}

      <div className="flex flex-col gap-7">
        {groups.map((group, groupIndex) => (
          <div key={groupIndex}>
            <div className="mb-3 flex items-center gap-3">
              <h2 className="pf-meta text-text-secondary">{phaseLabel(group.phase)}</h2>
              <span aria-hidden className="h-px flex-1 bg-border-subtle" />
            </div>
            <ol className="flex flex-col gap-2.5">
              {group.events.map((event) => {
                const attackTag =
                  typeof event.metadata.attack_tag === 'string' ? event.metadata.attack_tag : null
                const isJudge = event.role === 'assistant'
                return (
                  <li key={event.sequence}>
                    <Card padding="sm" className="flex gap-3.5">
                      {isJudge ? (
                        <JudgeAvatar personaType={personaType} size={36} />
                      ) : (
                        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-border-default bg-surface-2 text-[10px] font-bold tracking-wider text-text-tertiary">
                          YOU
                        </span>
                      )}
                      <div className="min-w-0 flex-1">
                        <div className="mb-1 flex flex-wrap items-baseline justify-between gap-2">
                          <span className="text-sm font-semibold text-text-primary">
                            {eventTypeLabel(event.event_type)}
                            {event.round !== null ? (
                              <span className="text-text-tertiary"> · Round {event.round}</span>
                            ) : null}
                          </span>
                          <span className="text-[11px] text-text-tertiary">
                            {formatEventTime(event.created_at)}
                          </span>
                        </div>
                        {event.content && (
                          <p className="text-sm leading-relaxed text-text-secondary">{event.content}</p>
                        )}
                        {attackTag && (
                          <span className="mt-2 inline-block rounded border border-border-default px-1.5 py-0.5 text-[9px] font-semibold tracking-[0.1em] text-text-tertiary uppercase">
                            {attackTag}
                          </span>
                        )}
                      </div>
                    </Card>
                  </li>
                )
              })}
            </ol>
          </div>
        ))}
        {groups.length === 0 && !conversation.isLoading && (
          <Card padding="lg" className="text-center text-sm text-text-tertiary">
            No conversation was recorded for this battle.
          </Card>
        )}
      </div>
    </div>
  )
}
