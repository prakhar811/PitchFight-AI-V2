import { motion } from 'framer-motion'
import { useState } from 'react'
import { ArrowRight, RotateCcw, Unlock } from 'lucide-react'
import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { Button } from '../../components/Button'
import { Card, CardTitle } from '../../components/Card'
import { CountUpNumber } from '../../components/CountUpNumber'
import { ErrorState } from '../../components/ErrorState'
import { LoadingState } from '../../components/LoadingState'
import { PageHeader } from '../../components/PageHeader'
import { JUDGE_DISPLAY_NAME, judgeAssetUrl } from '../../lib/judgeAssets'
import type { JudgePersonaType } from '../../lib/judgeAssets'
import { useCompleteSimulation, useScorecards } from '../simulation/api'
import { useSimulationRouteGuard } from '../simulation/simulationRouting'
import { DimensionRow } from './DimensionRow'
import { PITCH_DIMENSION_LABEL } from './dimensionLabels'

export function ScorePage() {
  const { simulationId = '' } = useParams()
  const navigate = useNavigate()
  const guard = useSimulationRouteGuard(simulationId, 'score')
  const scorecards = useScorecards(simulationId)
  const completeSimulation = useCompleteSimulation(simulationId)
  const [finishError, setFinishError] = useState<unknown>(null)

  if (guard.redirectTo) return <Navigate to={guard.redirectTo} replace />
  if (guard.isLoading || scorecards.isLoading) return <LoadingState label="Scoring your pitch…" />
  if (guard.error) return <ErrorState error={guard.error} onRetry={guard.refetch} />
  if (!guard.simulation) return null

  const pitch = scorecards.data?.pitch
  if (!pitch) {
    return <LoadingState label="The judges are finalizing your score…" />
  }

  const personaType = (guard.simulation.persona_type ?? 'skeptical_vc') as JudgePersonaType
  const judgeName = JUDGE_DISPLAY_NAME[personaType] ?? 'The Judge'
  const dealAvailable = guard.simulation.deal_status === 'AVAILABLE'
  // Only on scorecards graded from cited evidence.
  const dealNeeds = pitch.coaching?.deal_eligibility?.needed ?? []

  const dimensionEntries = Object.entries(pitch.dimensions)
  const strongest = dimensionEntries.reduce((best, entry) =>
    entry[1].score > best[1].score ? entry : best,
  )
  const weakest = dimensionEntries.reduce((worst, entry) =>
    entry[1].score < worst[1].score ? entry : worst,
  )

  async function handleFinish() {
    setFinishError(null)
    try {
      await completeSimulation.mutateAsync()
      navigate(`/arena/${simulationId}/report`)
    } catch (error) {
      setFinishError(error)
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Arena / Pitch Scorecard"
        title="Your pitch survived the pressure."
        subtitle={
          dealAvailable
            ? "Here's where you stand before negotiation."
            : "Here's where you stand after six rounds."
        }
      />

      <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
        <div className="flex flex-col gap-6">
          {/* --------------------------- hero score -------------------------- */}
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35 }}
          >
            <Card padding="lg" className="relative overflow-hidden">
              <div className="pf-spotlight" />
              <div className="relative flex flex-wrap items-center gap-7">
                <p className="font-display text-7xl leading-none font-black text-text-primary sm:text-8xl">
                  <CountUpNumber value={Math.round(Number(pitch.overall_score))} />
                  <span className="text-3xl text-text-tertiary sm:text-4xl"> / 100</span>
                </p>
                <div className="h-14 w-px bg-border-default max-sm:hidden" />
                <div>
                  <p className="font-display text-xl font-bold text-text-primary">
                    Overall pitch score
                  </p>
                  {pitch.overall_label && (
                    <p className="mt-1 text-text-secondary">{pitch.overall_label}</p>
                  )}
                </div>
              </div>
            </Card>
          </motion.div>

          {/* ----------------------- dimension breakdown --------------------- */}
          <Card padding="lg">
            <CardTitle>Dimension breakdown</CardTitle>
            <div>
              {dimensionEntries.map(([key, result], index) => (
                <DimensionRow
                  key={key}
                  label={PITCH_DIMENSION_LABEL[key] ?? key}
                  result={result}
                  index={index}
                />
              ))}
            </div>
          </Card>
        </div>

        {/* --------------------------- judge verdict -------------------------- */}
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35, delay: 0.1 }}
        >
          <Card padding="none" className="overflow-hidden lg:sticky lg:top-24">
            <div className="px-6 pt-6">
              <CardTitle>Judge verdict</CardTitle>
            </div>
            <div className="relative h-56 overflow-hidden">
              <img
                src={judgeAssetUrl(personaType, 'verdict')}
                alt={judgeName}
                className="h-full w-full object-cover object-top"
              />
              <div className="pf-scrim" />
            </div>
            <div className="flex flex-col gap-4 p-6">
              <div>
                <p className="font-display text-lg font-bold text-text-primary">{judgeName}</p>
                {pitch.feedback && (
                  <p className="mt-2 text-sm leading-relaxed text-text-secondary italic">
                    “{pitch.feedback}”
                  </p>
                )}
              </div>

              <div className="border-t border-border-subtle pt-4">
                <p className="pf-meta text-success-500">Strongest area</p>
                <p className="mt-1 text-sm font-semibold text-text-primary">
                  {PITCH_DIMENSION_LABEL[strongest[0]] ?? strongest[0]} ·{' '}
                  {Math.round(strongest[1].score)}/100
                </p>
              </div>
              <div className="border-t border-border-subtle pt-4">
                <p className="pf-meta text-warning-500">Weakest area</p>
                <p className="mt-1 text-sm font-semibold text-text-primary">
                  {PITCH_DIMENSION_LABEL[weakest[0]] ?? weakest[0]} · {Math.round(weakest[1].score)}
                  /100
                </p>
              </div>
            </div>
          </Card>
        </motion.div>
      </div>

      {Boolean(finishError) && (
        <div className="mt-6">
          <ErrorState
            error={finishError}
            fallbackMessage="Couldn't finish just now — your score is saved, try again."
            onRetry={handleFinish}
          />
        </div>
      )}

      {/* ----------------------------- action bar ---------------------------- */}
      <Card
        accent={dealAvailable}
        className="mt-6 flex flex-wrap items-center justify-between gap-5"
      >
        <div className="flex min-w-0 items-center gap-4">
          {dealAvailable && (
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-md border border-red-500/40 bg-red-500/10 text-red-500">
              <Unlock size={20} />
            </span>
          )}
          <div className="min-w-0">
            <p className="font-display text-lg font-bold text-text-primary">
              {dealAvailable ? 'Deal Room unlocked' : 'Battle complete'}
            </p>
            <p className="mt-0.5 text-sm text-text-secondary">
              {dealAvailable
                ? 'Your pitch qualifies for an optional investor negotiation.'
                : dealNeeds.length > 0
                  ? `To open the Deal Room next time, you need ${dealNeeds.join(' and ')}.`
                  : 'Wrap up to generate your final report.'}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-3">
          <Button variant="secondary" onClick={() => navigate(`/arena/${simulationId}/retry`)}>
            <RotateCcw size={16} /> Retry an answer
          </Button>
          {dealAvailable ? (
            <Button onClick={() => navigate(`/arena/${simulationId}/deal`)} size="lg">
              Enter negotiation <ArrowRight size={18} />
            </Button>
          ) : (
            <Button onClick={handleFinish} disabled={completeSimulation.isPending} size="lg">
              {completeSimulation.isPending ? 'Finishing…' : 'Finish'}
              {!completeSimulation.isPending && <ArrowRight size={18} />}
            </Button>
          )}
        </div>
      </Card>
    </div>
  )
}
