import { motion } from 'framer-motion'
import { ArrowRight, PencilLine, Users } from 'lucide-react'
import { Navigate, useNavigate } from 'react-router-dom'
import { Button } from '../../components/Button'
import { Card } from '../../components/Card'
import { ErrorState } from '../../components/ErrorState'
import { LoadingState } from '../../components/LoadingState'
import { PageHeader } from '../../components/PageHeader'
import { SetupStepper } from '../../components/SetupStepper'
import { ARENA_ERROR_COPY, isApiError } from '../../lib/apiError'
import { useGetPitch } from '../pitch/usePitches'
import {
  earliestIncompleteStep,
  SETUP_STEP_PATH,
  useSetupWizardStore,
} from '../../stores/setupWizardStore'
import type { JudgePersonaType } from '../../lib/judgeAssets'
import { ReadyCheckSummary } from './ReadyCheckSummary'
import { useStartSimulation } from './useStartSimulation'

export function ReadyCheckPage() {
  const navigate = useNavigate()
  const { pitchId, pitchDraft, personaType, difficulty } = useSetupWizardStore()

  const incompleteStep = earliestIncompleteStep({ pitchId, personaType, difficulty })
  const fallbackPitch = useGetPitch(!pitchDraft ? pitchId : null)
  const startSimulation = useStartSimulation()

  if (incompleteStep) {
    return <Navigate to={SETUP_STEP_PATH[incompleteStep]} replace />
  }

  const pitch = pitchDraft ?? fallbackPitch.data
  const notFoundError =
    isApiError(startSimulation.error) && startSimulation.error.kind === 'not_found'

  async function handleStart() {
    if (!pitchId || !personaType || !difficulty) return
    try {
      const result = await startSimulation.mutateAsync({
        pitch_id: pitchId,
        persona_type: personaType,
        difficulty,
      })
      navigate(`/arena/${result.simulation.id}`)
    } catch {
      // Surfaced via startSimulation.error below — nothing happened yet,
      // the setup wizard state is untouched so retrying is always safe.
    }
  }

  return (
    <div>
      <SetupStepper current="ready" />
      <PageHeader
        eyebrow="Enter Arena / Ready Check"
        title="Ready to step in?"
        subtitle="Review the matchup, then start the battle. Six rounds, no script."
      />

      {!pitch && fallbackPitch.isLoading && <LoadingState label="Loading your pitch…" />}

      {pitch && personaType && difficulty && (
        <ReadyCheckSummary
          pitch={pitch}
          personaType={personaType as JudgePersonaType}
          difficulty={difficulty}
        />
      )}

      {startSimulation.error && (
        <div className="mt-6">
          <ErrorState
            error={startSimulation.error}
            fallbackMessage={
              notFoundError
                ? "That pitch or judge couldn't be found — go back and check your setup."
                : (ARENA_ERROR_COPY[
                    isApiError(startSimulation.error) ? startSimulation.error.kind : 'unknown'
                  ] ?? 'Something went wrong starting the battle. Your setup is safe — try again.')
            }
            onRetry={handleStart}
          />
        </div>
      )}

      {/* Sticky commit bar — the single most important action on the page. */}
      <Card
        accent
        className="sticky bottom-20 z-20 mt-6 flex flex-wrap items-center justify-between gap-4 md:bottom-6"
      >
        <div className="min-w-0">
          <p className="font-display text-lg font-bold text-text-primary">
            {startSimulation.isPending ? 'Entering the arena…' : 'The room is ready.'}
          </p>
          <p className="mt-0.5 text-sm text-text-secondary">
            {startSimulation.isPending
              ? 'Warming up the judge — your setup is safe while we get the room ready.'
              : 'Your answers are scored on six real dimensions once the battle ends.'}
          </p>
        </div>
        <div className="flex flex-wrap gap-3">
          <Button variant="secondary" onClick={() => navigate('/arena/new/pitch')}>
            <PencilLine size={16} /> Edit pitch
          </Button>
          <Button variant="secondary" onClick={() => navigate('/arena/new/judge')}>
            <Users size={16} /> Change judge
          </Button>
          <Button onClick={handleStart} disabled={startSimulation.isPending} size="lg">
            {startSimulation.isPending ? 'Entering the arena…' : 'Start battle'}
            {!startSimulation.isPending && <ArrowRight size={18} />}
          </Button>
        </div>
      </Card>

      {startSimulation.isPending && (
        <motion.p
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          className="mt-4 text-center text-sm text-text-tertiary"
          role="status"
        >
          A cold judge can take a few extra seconds to arrive.
        </motion.p>
      )}
    </div>
  )
}
