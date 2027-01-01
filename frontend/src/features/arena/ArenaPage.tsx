import { AnimatePresence, motion } from 'framer-motion'
import { useState } from 'react'
import { ArrowRight } from 'lucide-react'
import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { Button } from '../../components/Button'
import { Card, CardTitle } from '../../components/Card'
import { ErrorState } from '../../components/ErrorState'
import { LoadingState } from '../../components/LoadingState'
import { isApiError } from '../../lib/apiError'
import { queryKeys } from '../../lib/queryKeys'
import { DIFFICULTY_LABEL, JUDGE_DISPLAY_NAME, judgeAssetUrl } from '../../lib/judgeAssets'
import type { JudgePersonaType } from '../../lib/judgeAssets'
import { useConversation, useSubmitAnswer } from '../simulation/api'
import { useSimulationRouteGuard } from '../simulation/simulationRouting'
import { BattleLog } from './BattleLog'
import { BattlePhaseBar } from './BattlePhaseBar'
import { PitchNotesPanel } from './PitchNotesPanel'
import { ThinkingState } from './ThinkingState'
import { useCurrentQuestion } from './useCurrentQuestion'

const MAX_BATTLE_ROUNDS = 6

export function ArenaPage() {
  const { simulationId = '' } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const guard = useSimulationRouteGuard(simulationId, 'battle')
  const conversation = useConversation(simulationId)
  const submitAnswer = useSubmitAnswer(simulationId)
  const [answer, setAnswer] = useState('')
  const [persistedNotice, setPersistedNotice] = useState(false)

  const currentQuestion = useCurrentQuestion(simulationId, conversation.data?.events)

  if (guard.redirectTo) return <Navigate to={guard.redirectTo} replace />
  if (guard.isLoading) return <LoadingState label="Entering the arena…" />
  if (guard.error) return <ErrorState error={guard.error} onRetry={guard.refetch} />
  if (!guard.simulation) return null

  const simulation = guard.simulation
  const personaType = (simulation.persona_type ?? 'skeptical_vc') as JudgePersonaType
  const judgeName = JUDGE_DISPLAY_NAME[personaType] ?? simulation.persona_type ?? 'The Judge'
  const wordCount = answer.trim() ? answer.trim().split(/\s+/).length : 0

  async function handleSubmit() {
    if (!answer.trim() || submitAnswer.isPending) return
    setPersistedNotice(false)
    try {
      const result = await submitAnswer.mutateAsync({ answer })
      if (result.pitch_scorecard) {
        navigate(`/arena/${simulationId}/score`)
        return
      }
      setAnswer('')
    } catch (error) {
      if (isApiError(error) && error.kind === 'conflict') {
        queryClient.invalidateQueries({ queryKey: queryKeys.simulations.state(simulationId) })
        return
      }
      // submit_answer always persists the founder's answer before calling
      // the judge — any failure here means the answer is safe, only the
      // judge's reply didn't come back yet (see PHASE_16_RELIABILITY.md).
      setPersistedNotice(true)
    }
  }

  return (
    <div className="flex flex-col gap-6">
      {/* ------------------------- arena title bar ------------------------- */}
      <motion.div
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.35 }}
        className="relative overflow-hidden rounded-lg border border-border-subtle"
      >
        <img
          src={judgeAssetUrl(personaType, 'desk')}
          alt=""
          aria-hidden
          className="absolute inset-0 h-full w-full object-cover object-top opacity-30 grayscale"
        />
        <div
          aria-hidden
          className="absolute inset-0"
          style={{
            background:
              'radial-gradient(40rem 16rem at 80% -20%, rgba(229,52,43,0.28), transparent 65%),' +
              'linear-gradient(90deg, rgba(11,11,13,0.96) 25%, rgba(11,11,13,0.72) 100%)',
          }}
        />
        <div className="relative flex flex-wrap items-center justify-between gap-4 px-6 py-6 sm:px-8">
          <div>
            <h1 className="pf-display text-4xl tracking-[-0.02em] text-text-primary uppercase sm:text-5xl">
              The Arena
            </h1>
            <p className="mt-1.5 text-sm text-text-secondary">
              {judgeName} <span className="text-text-tertiary">/</span>{' '}
              {DIFFICULTY_LABEL[simulation.difficulty]}
            </p>
          </div>
          <div className="flex items-center gap-5">
            <span className="flex items-center gap-2 text-xs font-medium">
              <span
                aria-hidden
                className={`h-2 w-2 rounded-full ${
                  simulation.status === 'ACTIVE'
                    ? 'bg-success-500 shadow-[0_0_10px_var(--pf-success-glow)] motion-safe:animate-pulse'
                    : 'bg-text-tertiary'
                }`}
              />
              <span className={simulation.status === 'ACTIVE' ? 'text-success-500' : 'text-text-tertiary'}>
                {simulation.status === 'ACTIVE' ? 'Connected' : 'Ended'}
              </span>
            </span>
            <span className="rounded-md border border-border-default bg-surface/80 px-4 py-2 text-sm font-semibold text-text-primary">
              Round {Math.min(simulation.battle_round_count, MAX_BATTLE_ROUNDS)} of {MAX_BATTLE_ROUNDS}
            </span>
          </div>
        </div>
      </motion.div>

      <BattlePhaseBar phase={simulation.current_phase} dealStatus={simulation.deal_status} />

      <div className="grid gap-6 lg:grid-cols-[1.9fr_1fr]">
        <div className="flex flex-col gap-5">
          {/* ---------------------- judge stage ---------------------- */}
          <div className="relative overflow-hidden rounded-lg border border-border-subtle">
            <img
              src={judgeAssetUrl(personaType, 'desk')}
              alt={judgeName}
              className="h-[300px] w-full object-cover object-center sm:h-[400px]"
            />
            <div className="pf-scrim" />
            <div className="absolute inset-x-0 bottom-0 flex flex-wrap items-end justify-between gap-3 p-5 sm:p-7">
              <div>
                <h2 className="pf-display text-3xl text-text-primary drop-shadow-lg">{judgeName}</h2>
                <p className="pf-meta mt-1">AI Judge</p>
              </div>
              {submitAnswer.isPending && (
                <span className="flex items-center gap-2 text-sm text-text-secondary">
                  <span aria-hidden className="flex gap-1">
                    {[0, 1, 2].map((i) => (
                      <span
                        key={i}
                        className="h-1.5 w-1.5 rounded-full bg-red-500 motion-safe:animate-pulse"
                        style={{ animationDelay: `${i * 180}ms` }}
                      />
                    ))}
                  </span>
                  Judge is thinking…
                </span>
              )}
            </div>
          </div>

          {/* ---------------------- question card ---------------------- */}
          <Card padding="none" className="overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border-subtle px-6 py-4">
              {currentQuestion?.attack_tag ? (
                <span className="rounded border border-red-500/60 px-2.5 py-1 text-[10px] font-bold tracking-[0.14em] text-red-400 uppercase">
                  {currentQuestion.attack_tag}
                </span>
              ) : (
                <span />
              )}
              <span className="text-sm text-text-tertiary">
                Question {Math.min(simulation.battle_round_count, MAX_BATTLE_ROUNDS)} of{' '}
                {MAX_BATTLE_ROUNDS}
              </span>
            </div>
            <div className="px-6 py-7">
              <AnimatePresence mode="wait">
                <motion.p
                  key={currentQuestion?.question ?? 'none'}
                  initial={{ opacity: 0, y: 10 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -10 }}
                  transition={{ duration: 0.25 }}
                  className="font-display text-2xl leading-snug font-bold text-text-primary sm:text-[1.75rem]"
                >
                  {currentQuestion?.question ?? 'Waiting for the judge…'}
                </motion.p>
              </AnimatePresence>
            </div>
          </Card>

          {/* ---------------------- response composer ---------------------- */}
          <Card>
            {submitAnswer.isPending && (
              <div className="mb-5">
                <ThinkingState
                  judgeName={judgeName}
                  task="analyzing"
                  portraitUrl={judgeAssetUrl(personaType, 'avatar')}
                />
              </div>
            )}

            {persistedNotice && !submitAnswer.isPending && (
              <div className="mb-5">
                <ErrorState
                  error={submitAnswer.error}
                  fallbackMessage="Your answer was saved. The judge couldn't respond yet — try again."
                  onRetry={handleSubmit}
                />
              </div>
            )}

            <textarea
              id="your-response"
              aria-label="Your response"
              value={answer}
              onChange={(event) => setAnswer(event.target.value)}
              placeholder="Type your response…"
              disabled={submitAnswer.isPending}
              rows={5}
              className="w-full resize-y rounded-md border border-border-default bg-deep/60 px-4 py-3.5 text-text-primary transition-colors duration-200 outline-none placeholder:text-text-tertiary hover:border-border-strong focus:border-red-500"
            />
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
              <span className="text-xs text-text-tertiary">
                {wordCount} {wordCount === 1 ? 'word' : 'words'}
              </span>
              <Button onClick={handleSubmit} disabled={submitAnswer.isPending || !answer.trim()}>
                {submitAnswer.isPending ? 'Awaiting the judge…' : 'Submit answer'}
                {!submitAnswer.isPending && <ArrowRight size={16} />}
              </Button>
            </div>
          </Card>
        </div>

        {/* ----------------------------- right rail ---------------------------- */}
        <div className="flex flex-col gap-5">
          <Card>
            <CardTitle
              action={
                simulation.status === 'ACTIVE' ? (
                  <span className="flex items-center gap-1.5 text-xs font-semibold text-red-500">
                    <span className="h-1.5 w-1.5 rounded-full bg-red-500 motion-safe:animate-pulse" />
                    Live
                  </span>
                ) : undefined
              }
            >
              Battle Log
            </CardTitle>
            {conversation.isLoading ? (
              <LoadingState label="Loading the log…" />
            ) : (
              <BattleLog events={conversation.data?.events ?? []} />
            )}
          </Card>

          <Card>
            <PitchNotesPanel pitch={simulation.pitch_snapshot} />
          </Card>
        </div>
      </div>
    </div>
  )
}
