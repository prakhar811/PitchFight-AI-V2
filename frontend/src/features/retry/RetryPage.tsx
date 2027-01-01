import { useMemo, useState } from 'react'
import { ArrowLeft, ArrowRight, Quote, Sparkles } from 'lucide-react'
import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { Button } from '../../components/Button'
import { Card, CardTitle } from '../../components/Card'
import { JudgeAvatar } from '../../components/JudgeAvatar'
import { ErrorState } from '../../components/ErrorState'
import { LoadingState } from '../../components/LoadingState'
import { PageHeader } from '../../components/PageHeader'
import { Textarea } from '../../components/Textarea'
import { useToast } from '../../stores/toastStore'
import { useConversation, useSubmitRetry } from '../simulation/api'
import { useSimulationRouteGuard } from '../simulation/simulationRouting'
import { ThinkingState } from '../arena/ThinkingState'
import { JUDGE_DISPLAY_NAME, judgeAssetUrl } from '../../lib/judgeAssets'
import type { JudgePersonaType } from '../../lib/judgeAssets'
import { isMessageSaved } from '../../lib/apiError'
import { MAX_MESSAGE_CHARS, type ConversationEventRead } from '../../types/api'

interface AnswerOption {
  event: ConversationEventRead
  precedingQuestion: string | null
}

function buildAnswerOptions(events: ConversationEventRead[]): AnswerOption[] {
  const options: AnswerOption[] = []
  let lastQuestion: string | null = null
  for (const event of events) {
    if (event.event_type === 'judge_question' || event.event_type === 'judge_followup') {
      lastQuestion = event.content
    } else if (event.event_type === 'founder_answer') {
      options.push({ event, precedingQuestion: lastQuestion })
    }
  }
  return options
}

export function RetryPage() {
  const { simulationId = '' } = useParams()
  const navigate = useNavigate()
  const addToast = useToast()
  const guard = useSimulationRouteGuard(simulationId, 'retry')
  const conversation = useConversation(simulationId)
  const submitRetry = useSubmitRetry(simulationId)

  const answerOptions = useMemo(
    () => buildAnswerOptions(conversation.data?.events ?? []),
    [conversation.data],
  )
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null)
  const [retryAnswer, setRetryAnswer] = useState('')

  if (guard.redirectTo) return <Navigate to={guard.redirectTo} replace />
  if (guard.isLoading) return <LoadingState label="Loading retry coaching…" />
  if (guard.error) return <ErrorState error={guard.error} onRetry={guard.refetch} />
  if (!guard.simulation) return null

  const effectiveIndex = selectedIndex ?? answerOptions.length - 1
  const selected = answerOptions[effectiveIndex]
  const personaType = (guard.simulation.persona_type ?? 'skeptical_vc') as JudgePersonaType
  const judgeName = JUDGE_DISPLAY_NAME[personaType] ?? 'The Judge'

  async function handleSubmit() {
    if (!selected || !retryAnswer.trim()) return
    try {
      await submitRetry.mutateAsync({
        original_answer: selected.event.content ?? '',
        retry_answer: retryAnswer,
      })
      addToast('Coach feedback ready.')
    } catch {
      // surfaced via submitRetry.error below
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Arena / Retry Coaching"
        title="Take another shot."
        subtitle="Pick a round to sharpen, then try again — a retry never costs you a turn."
        action={
          <Button variant="secondary" onClick={() => navigate(`/arena/${simulationId}/score`)}>
            <ArrowLeft size={16} /> Back to scorecard
          </Button>
        }
      />

      {answerOptions.length === 0 ? (
        <Card padding="lg" className="text-center text-text-secondary">
          No answers are available to retry yet.
        </Card>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          {/* ------------------------- rewrite panel ------------------------ */}
          <Card padding="lg" className="flex flex-col gap-5">
            <div>
              <label htmlFor="retry-answer-select" className="pf-meta mb-2 block">
                Which round?
              </label>
              <select
                id="retry-answer-select"
                value={effectiveIndex}
                onChange={(event) => setSelectedIndex(Number(event.target.value))}
                className="min-h-11 w-full rounded-md border border-border-default bg-deep/60 px-3 text-sm text-text-primary transition-colors outline-none hover:border-border-strong focus:border-red-500"
              >
                {answerOptions.map((option, index) => (
                  <option key={option.event.sequence} value={index}>
                    Round {option.event.round ?? index + 1}
                    {option.precedingQuestion ? ` — ${option.precedingQuestion.slice(0, 44)}…` : ''}
                  </option>
                ))}
              </select>
            </div>

            {selected?.precedingQuestion && (
              <div className="rounded-md border border-border-subtle bg-surface-2/50 p-4">
                <div className="mb-2 flex items-center gap-2">
                  <JudgeAvatar personaType={personaType} size={28} />
                  <span className="pf-meta">{judgeName} asked</span>
                </div>
                <p className="font-display text-lg leading-snug font-bold text-text-primary">
                  {selected.precedingQuestion}
                </p>
              </div>
            )}

            <div className="border-l-2 border-border-default pl-4">
              <p className="pf-meta mb-1.5">Your original answer</p>
              <p className="text-sm leading-relaxed text-text-secondary">{selected?.event.content}</p>
            </div>

            <Textarea
              label="Improved answer"
              value={retryAnswer}
              onChange={(event) => setRetryAnswer(event.target.value)}
              placeholder="Sharpen your response with specifics and evidence…"
              rows={5}
              maxLength={MAX_MESSAGE_CHARS}
              disabled={submitRetry.isPending}
            />

            <div className="flex flex-wrap justify-end gap-3">
              <Button variant="secondary" onClick={() => navigate(`/arena/${simulationId}/score`)}>
                Skip retry
              </Button>
              <Button onClick={handleSubmit} disabled={submitRetry.isPending || !retryAnswer.trim()}>
                {submitRetry.isPending ? 'Sending…' : 'Submit improved answer'}
                {!submitRetry.isPending && <ArrowRight size={16} />}
              </Button>
            </div>
          </Card>

          {/* ------------------------ coach feedback ------------------------ */}
          <Card padding="lg" className="flex flex-col gap-5">
            <CardTitle>Coach feedback</CardTitle>

            {submitRetry.isPending && (
              <ThinkingState
                judgeName={judgeName}
                task="analyzing"
                portraitUrl={judgeAssetUrl(personaType, 'avatar')}
              />
            )}

            {submitRetry.error && !submitRetry.isPending && (
              <ErrorState
                error={submitRetry.error}
                fallbackMessage={
                  isMessageSaved(submitRetry.error)
                    ? "Couldn't get feedback just now — your answers are safe, try again."
                    : undefined
                }
                onRetry={handleSubmit}
              />
            )}

            {submitRetry.data && (
              <div className="flex flex-col gap-4">
                <span
                  className={`flex w-fit items-center gap-2 rounded-full px-3 py-1.5 text-xs font-bold tracking-[0.08em] uppercase ${
                    submitRetry.data.feedback.improved
                      ? 'bg-success-500/15 text-success-500'
                      : 'bg-warning-500/15 text-warning-500'
                  }`}
                >
                  <span
                    aria-hidden
                    className={`h-1.5 w-1.5 rounded-full ${
                      submitRetry.data.feedback.improved ? 'bg-success-500' : 'bg-warning-500'
                    }`}
                  />
                  {submitRetry.data.feedback.improved ? 'Improved' : 'Not there yet'}
                </span>

                <div className="relative rounded-md border border-border-subtle bg-surface-2/50 p-5">
                  <Quote size={16} className="mb-2 text-red-500" />
                  <p className="text-sm leading-relaxed text-text-primary">
                    {submitRetry.data.feedback.feedback}
                  </p>
                </div>

                {submitRetry.data.feedback.remaining_gap && (
                  <div className="rounded-md border border-warning-500/30 bg-warning-500/5 p-4">
                    <p className="pf-meta text-warning-500">Remaining gap</p>
                    <p className="mt-1.5 text-sm leading-relaxed text-text-secondary">
                      {submitRetry.data.feedback.remaining_gap}
                    </p>
                  </div>
                )}

                <Button onClick={() => navigate(`/arena/${simulationId}/score`)}>
                  Continue to scorecard <ArrowRight size={16} />
                </Button>
              </div>
            )}

            {!submitRetry.data && !submitRetry.isPending && !submitRetry.error && (
              <div className="flex flex-1 flex-col items-center justify-center gap-3 rounded-md border border-dashed border-border-default bg-deep/40 px-6 py-12 text-center">
                <Sparkles size={22} className="text-text-tertiary" />
                <p className="text-sm text-text-secondary">
                  Submit an improved answer to see the judge's reaction.
                </p>
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  )
}
