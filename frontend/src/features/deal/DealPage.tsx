import { AnimatePresence, motion } from 'framer-motion'
import { useState } from 'react'
import { Handshake, Send } from 'lucide-react'
import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { Button } from '../../components/Button'
import { Card, CardTitle } from '../../components/Card'
import { JudgeAvatar } from '../../components/JudgeAvatar'
import { ErrorState } from '../../components/ErrorState'
import { LoadingState } from '../../components/LoadingState'
import { PageHeader } from '../../components/PageHeader'
import { Textarea } from '../../components/Textarea'
import { canSendAgain, isMessageSaved } from '../../lib/apiError'
import { JUDGE_DISPLAY_NAME, judgeAssetUrl } from '../../lib/judgeAssets'
import type { JudgePersonaType } from '../../lib/judgeAssets'
import { useCompleteSimulation, useConversation, useSubmitDeal } from '../simulation/api'
import { useSimulationRouteGuard } from '../simulation/simulationRouting'
import { ThinkingState } from '../arena/ThinkingState'
import { MAX_MESSAGE_CHARS, type ConversationEventRead } from '../../types/api'

function isDealMessage(event: ConversationEventRead): boolean {
  return event.event_type === 'founder_deal_message' || event.event_type === 'judge_deal_response'
}

export function DealPage() {
  const { simulationId = '' } = useParams()
  const navigate = useNavigate()
  const guard = useSimulationRouteGuard(simulationId, 'deal')
  const conversation = useConversation(simulationId)
  const submitDeal = useSubmitDeal(simulationId)
  const completeSimulation = useCompleteSimulation(simulationId)
  const [message, setMessage] = useState('')

  if (guard.redirectTo) return <Navigate to={guard.redirectTo} replace />
  if (guard.isLoading) return <LoadingState label="Loading the deal room…" />
  if (guard.error) return <ErrorState error={guard.error} onRetry={guard.refetch} />
  if (!guard.simulation) return null

  const simulation = guard.simulation
  if (simulation.current_phase === 'RETRY' && simulation.deal_status !== 'AVAILABLE') {
    return <Navigate to={`/arena/${simulationId}/score`} replace />
  }

  const personaType = (simulation.persona_type ?? 'skeptical_vc') as JudgePersonaType
  const judgeName = JUDGE_DISPLAY_NAME[personaType] ?? 'The Judge'
  const messages = (conversation.data?.events ?? []).filter(isDealMessage)

  if (simulation.current_phase === 'DEAL_SCORING') {
    return (
      <div>
        <PageHeader eyebrow="Arena / Deal Room" title="Finalizing the negotiation" />
        <Card padding="lg">
          <ThinkingState judgeName={judgeName} task="finalizing" portraitUrl={judgeAssetUrl(personaType, 'avatar')} />
          <div className="mt-5">
            <Button
              variant="secondary"
              onClick={() =>
                completeSimulation.mutate(undefined, {
                  onSuccess: () => navigate(`/arena/${simulationId}/report`),
                })
              }
              disabled={completeSimulation.isPending}
            >
              {completeSimulation.isPending ? 'Finishing…' : 'Finish scoring'}
            </Button>
          </div>
        </Card>
      </div>
    )
  }

  async function send(finalize: boolean) {
    if (!message.trim() || submitDeal.isPending) return
    try {
      const result = await submitDeal.mutateAsync({
        message,
        finalize,
        round: simulation.deal_round_count + 1,
      })
      setMessage('')
      if (finalize && result.final_scorecard) {
        navigate(`/arena/${simulationId}/report`)
      }
    } catch {
      // shown via submitDeal.error below
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Arena / Deal Room"
        title={`Negotiating with ${judgeName}.`}
        subtitle="Free-form terms. Make your case, then close when you're ready."
      />

      <div className="grid gap-6 lg:grid-cols-[1fr_1.9fr]">
        {/* ---------------------- judge presence panel --------------------- */}
        <div className="relative overflow-hidden rounded-lg border border-border-subtle lg:sticky lg:top-24 lg:self-start">
          <img
            src={judgeAssetUrl(personaType, 'desk')}
            alt={judgeName}
            className="h-56 w-full object-cover object-center lg:h-80"
          />
          <div className="pf-scrim" />
          <div className="absolute inset-x-0 bottom-0 p-5">
            <p className="pf-eyebrow pf-eyebrow-red mb-1.5">At the table</p>
            <p className="font-display text-2xl font-bold text-text-primary drop-shadow">{judgeName}</p>
            <p className="mt-1 text-sm text-text-secondary">
              Round {simulation.deal_round_count || 1} of negotiation
            </p>
          </div>
        </div>

        {/* ---------------------------- transcript -------------------------- */}
        <Card className="flex flex-col">
          <CardTitle>Negotiation</CardTitle>

          <div className="flex max-h-[26rem] flex-1 flex-col gap-3 overflow-y-auto pr-1">
            {conversation.isLoading && <LoadingState label="Loading negotiation…" />}
            <AnimatePresence initial={false}>
              {messages.map((event) => (
                <MessageBubble key={event.sequence} event={event} personaType={personaType} />
              ))}
            </AnimatePresence>
            {messages.length === 0 && !conversation.isLoading && (
              <div className="rounded-md border border-dashed border-border-default bg-deep/40 px-5 py-8 text-center">
                <Handshake size={22} className="mx-auto mb-3 text-text-tertiary" />
                <p className="text-sm text-text-secondary">
                  Open with your offer — the judge will respond in kind.
                </p>
              </div>
            )}
          </div>

          {submitDeal.isPending && (
            <div className="mt-4">
              <ThinkingState
                judgeName={judgeName}
                task="deal"
                portraitUrl={judgeAssetUrl(personaType, 'avatar')}
              />
            </div>
          )}

          {submitDeal.error && !submitDeal.isPending && (
            <div className="mt-4">
              <ErrorState
                error={submitDeal.error}
                fallbackMessage={
                  !isMessageSaved(submitDeal.error)
                    ? undefined
                    : submitDeal.variables?.finalize
                      ? "The negotiation was saved. Final scoring couldn't finish yet — try again."
                      : "Your message was saved. The judge didn't respond yet — try again."
                }
                onRetry={
                  canSendAgain(submitDeal.error)
                    ? () => send(Boolean(submitDeal.variables?.finalize))
                    : undefined
                }
              />
            </div>
          )}

          <div className="mt-5 border-t border-border-subtle pt-5">
            <Textarea
              label="Your message"
              value={message}
              onChange={(event) => setMessage(event.target.value)}
              placeholder="Make your case…"
              rows={3}
              maxLength={MAX_MESSAGE_CHARS}
              disabled={submitDeal.isPending}
            />
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
              <p className="text-xs text-text-tertiary">
                Finalizing ends the negotiation and scores the deal.
              </p>
              <div className="flex flex-wrap gap-3">
                <Button
                  variant="destructive"
                  onClick={() => send(true)}
                  disabled={submitDeal.isPending || !message.trim()}
                >
                  Finalize negotiation
                </Button>
                <Button onClick={() => send(false)} disabled={submitDeal.isPending || !message.trim()}>
                  Send <Send size={15} />
                </Button>
              </div>
            </div>
          </div>
        </Card>
      </div>
    </div>
  )
}

function MessageBubble({
  event,
  personaType,
}: {
  event: ConversationEventRead
  personaType: JudgePersonaType
}) {
  const isFounder = event.event_type === 'founder_deal_message'
  const negotiationTag =
    typeof event.metadata.negotiation_tag === 'string' ? event.metadata.negotiation_tag : null

  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.22 }}
      className={`flex items-start gap-3 ${isFounder ? 'flex-row-reverse' : ''}`}
    >
      {!isFounder && (
        <JudgeAvatar personaType={personaType} size={32} className="mt-0.5" />
      )}
      <div className={`flex max-w-[85%] flex-col gap-1.5 ${isFounder ? 'items-end' : 'items-start'}`}>
        <div
          className={`rounded-lg px-4 py-2.5 text-sm leading-relaxed ${
            isFounder
              ? 'rounded-tr-sm border border-red-500/30 bg-red-500/10 text-text-primary'
              : 'rounded-tl-sm border border-border-subtle bg-surface-2 text-text-primary'
          }`}
        >
          {event.content}
        </div>
        {negotiationTag && (
          <span className="rounded border border-border-default px-1.5 py-0.5 text-[9px] font-semibold tracking-[0.12em] text-text-tertiary uppercase">
            {negotiationTag}
          </span>
        )}
      </div>
    </motion.div>
  )
}
