import { motion } from 'framer-motion'
import { ArrowRight, LayoutDashboard, PlayCircle, RefreshCw } from 'lucide-react'
import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { Button } from '../../components/Button'
import { Card, CardTitle } from '../../components/Card'
import { CountUpNumber } from '../../components/CountUpNumber'
import { ErrorState } from '../../components/ErrorState'
import { LoadingState } from '../../components/LoadingState'
import { JUDGE_DISPLAY_NAME, judgeAssetUrl } from '../../lib/judgeAssets'
import type { JudgePersonaType } from '../../lib/judgeAssets'
import { useSetupWizardStore } from '../../stores/setupWizardStore'
import { useScorecards } from '../simulation/api'
import { useSimulationRouteGuard } from '../simulation/simulationRouting'
import { DimensionRow } from '../score/DimensionRow'
import { DEAL_DIMENSION_LABEL, PITCH_DIMENSION_LABEL } from '../score/dimensionLabels'

export function ReportPage() {
  const { simulationId = '' } = useParams()
  const navigate = useNavigate()
  const guard = useSimulationRouteGuard(simulationId, 'report')
  const scorecards = useScorecards(simulationId)
  const startRematch = useSetupWizardStore((state) => state.startRematch)

  if (guard.redirectTo) return <Navigate to={guard.redirectTo} replace />
  if (guard.isLoading || scorecards.isLoading)
    return <LoadingState label="Preparing your report…" />
  if (guard.error) return <ErrorState error={guard.error} onRetry={guard.refetch} />
  if (!guard.simulation) return null

  const { pitch, deal, final } = scorecards.data ?? {}
  if (!final) {
    return <LoadingState label="Finalizing your report…" />
  }

  const simulation = guard.simulation
  const personaType = (simulation.persona_type ?? 'skeptical_vc') as JudgePersonaType
  const judgeName = JUDGE_DISPLAY_NAME[personaType] ?? 'The Judge'
  const isPitchAndDeal = final.basis === 'PITCH_AND_DEAL'

  function handleRematch() {
    if (simulation.pitch_id) {
      startRematch(simulation.pitch_id, simulation.pitch_snapshot)
    }
    navigate('/arena/new/pitch')
  }

  return (
    <div>
      {/* -------------------------- verdict hero -------------------------- */}
      <motion.div
        initial={{ opacity: 0, y: 14 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.4 }}
        className="relative overflow-hidden rounded-lg border border-border-subtle"
      >
        <img
          src={judgeAssetUrl(personaType, 'verdict')}
          alt=""
          aria-hidden
          className="absolute inset-y-0 right-0 h-full w-1/2 object-cover object-top opacity-35 grayscale"
        />
        <div
          aria-hidden
          className="absolute inset-0"
          style={{
            background:
              'radial-gradient(34rem 20rem at 20% 0%, rgba(229,52,43,0.22), transparent 62%),' +
              'linear-gradient(90deg, var(--pf-bg-surface) 40%, rgba(20,20,22,0.75) 70%, rgba(20,20,22,0.35) 100%)',
          }}
        />
        <div className="relative px-7 py-12 sm:px-10 sm:py-16">
          <p className="pf-eyebrow pf-eyebrow-red mb-4">Final battle report</p>
          <p className="font-display text-7xl leading-none font-black text-text-primary sm:text-8xl">
            <CountUpNumber value={Math.round(Number(final.overall_score))} />
            <span className="text-3xl text-text-tertiary sm:text-4xl"> / 100</span>
          </p>
          {final.overall_label && (
            <p className="mt-4 font-display text-2xl font-bold text-text-primary sm:text-3xl">
              {final.overall_label}
            </p>
          )}
          <p className="mt-3 max-w-md text-text-secondary">
            {isPitchAndDeal
              ? 'You pitched, you defended, and you closed. Here is the full picture.'
              : 'Six rounds under pressure. Here is the full picture.'}
          </p>
        </div>
      </motion.div>

      {/* --------------------------- composition --------------------------- */}
      <Card className="mt-6">
        <CardTitle>How this score was built</CardTitle>
        {isPitchAndDeal ? (
          <div className="grid gap-4 sm:grid-cols-2">
            {/* Pitch always reads before deal, regardless of the order the
                backend's JSON object happens to serialize them in. */}
            {Object.entries(final.dimensions)
              .sort(([a], [b]) => (a === 'pitch' ? -1 : b === 'pitch' ? 1 : 0))
              .map(([key, result]) => (
                <div
                  key={key}
                  className="rounded-md border border-border-subtle bg-surface-2/50 p-5"
                >
                  <p className="pf-meta">
                    {key === 'pitch' ? 'Pitch Score' : 'Deal Score'} — {Math.round(result.weight)}%
                  </p>
                  <p className="mt-2 font-display text-3xl font-black text-text-primary">
                    {Math.round(result.score)}
                    <span className="text-base text-text-tertiary"> / 100</span>
                  </p>
                  <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-surface-3">
                    <motion.div
                      className="h-full rounded-full bg-red-500"
                      initial={{ width: 0 }}
                      animate={{
                        width: `${Math.max(0, Math.min(100, result.score))}%`,
                      }}
                      transition={{ duration: 0.6, ease: 'easeOut' }}
                    />
                  </div>
                </div>
              ))}
          </div>
        ) : (
          <div className="rounded-md border border-border-subtle bg-surface-2/50 p-5">
            <p className="text-sm leading-relaxed text-text-primary">
              Pitch contribution — 100% (the deal phase was skipped or unavailable).
            </p>
          </div>
        )}
      </Card>

      <div className="mt-6 grid gap-6 lg:grid-cols-[2fr_1fr]">
        <div className="flex flex-col gap-6">
          {pitch && (
            <Card padding="lg">
              <CardTitle>Pitch dimensions</CardTitle>
              <div>
                {Object.entries(pitch.dimensions).map(([key, result], index) => (
                  <DimensionRow
                    key={key}
                    label={PITCH_DIMENSION_LABEL[key] ?? key}
                    result={result}
                    index={index}
                  />
                ))}
              </div>
            </Card>
          )}

          {deal && (
            <Card padding="lg">
              <CardTitle>Deal dimensions</CardTitle>
              <div>
                {Object.entries(deal.dimensions).map(([key, result], index) => (
                  <DimensionRow
                    key={key}
                    label={DEAL_DIMENSION_LABEL[key] ?? key}
                    result={result}
                    index={index}
                  />
                ))}
              </div>
            </Card>
          )}
        </div>

        <Card padding="none" className="overflow-hidden lg:sticky lg:top-24 lg:self-start">
          <div className="relative h-52 overflow-hidden">
            <img
              src={judgeAssetUrl(personaType, 'verdict')}
              alt={judgeName}
              className="h-full w-full object-cover object-top"
            />
            <div className="pf-scrim" />
            <p className="absolute inset-x-0 bottom-0 p-5 font-display text-xl font-bold text-text-primary drop-shadow">
              {judgeName}'s take
            </p>
          </div>
          <div className="flex flex-col gap-4 p-6">
            {pitch?.feedback && (
              <p className="text-sm leading-relaxed text-text-primary italic">“{pitch.feedback}”</p>
            )}
            {deal?.feedback && (
              <p className="border-t border-border-subtle pt-4 text-sm leading-relaxed text-text-secondary">
                <span className="pf-meta block pb-1.5">On the negotiation</span>
                {deal.feedback}
              </p>
            )}
            {!pitch?.feedback && !deal?.feedback && (
              <p className="text-sm text-text-tertiary">
                No written verdict was recorded for this battle.
              </p>
            )}
          </div>
        </Card>
      </div>

      {/* ----------------------------- actions ----------------------------- */}
      <Card className="mt-6 flex flex-wrap items-center justify-between gap-5">
        <div className="min-w-0">
          <p className="font-display text-lg font-bold text-text-primary">Go again?</p>
          <p className="mt-0.5 text-sm text-text-secondary">
            A rematch reuses this pitch — pick a new judge and pressure level.
          </p>
        </div>
        <div className="flex flex-wrap gap-3">
          <Button variant="ghost" onClick={() => navigate(`/history/${simulationId}`)}>
            <PlayCircle size={16} /> View replay
          </Button>
          <Button variant="secondary" onClick={() => navigate('/dashboard')}>
            <LayoutDashboard size={16} /> Command Center
          </Button>
          <Button onClick={handleRematch} size="lg">
            <RefreshCw size={17} /> Rematch <ArrowRight size={17} />
          </Button>
        </div>
      </Card>
    </div>
  )
}
