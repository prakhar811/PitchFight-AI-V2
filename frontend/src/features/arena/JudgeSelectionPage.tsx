import { ArrowLeft, ArrowRight, BarChart3, FileText, Gauge, MessageSquare, User } from 'lucide-react'
import { Navigate, useNavigate } from 'react-router-dom'
import { BattleBrief, type BriefDetail, type ChecklistItem } from '../../components/BattleBrief'
import { Button } from '../../components/Button'
import { Card } from '../../components/Card'
import { ErrorState } from '../../components/ErrorState'
import { LoadingState } from '../../components/LoadingState'
import { PageHeader } from '../../components/PageHeader'
import { SetupStepper } from '../../components/SetupStepper'
import { DIFFICULTY_LABEL, JUDGE_DISPLAY_NAME } from '../../lib/judgeAssets'
import { isPitchStepComplete, useSetupWizardStore } from '../../stores/setupWizardStore'
import type { Difficulty, JudgePersonaRead } from '../../types/api'
import { DifficultyCard } from './DifficultyCard'
import { JudgeCard } from './JudgeCard'
import { useJudgePersonas } from './useJudgePersonas'

const DIFFICULTIES: Difficulty[] = ['PRACTICE', 'JUDGE', 'INVESTOR']

export function JudgeSelectionPage() {
  const navigate = useNavigate()
  const { pitchId, pitchDraft, personaType, difficulty, setPersonaType, setDifficulty } =
    useSetupWizardStore()
  const personas = useJudgePersonas()

  if (!isPitchStepComplete({ pitchId })) {
    return <Navigate to="/arena/new/pitch" replace />
  }

  const canContinue = Boolean(personaType && difficulty)
  const checklist: ChecklistItem[] = [
    { label: 'Pitch ready', done: true },
    { label: 'Judge selected', done: Boolean(personaType) },
    { label: 'Difficulty selected', done: Boolean(difficulty) },
  ]
  const details: BriefDetail[] = [
    {
      icon: <FileText size={15} />,
      label: 'Project',
      value: pitchDraft?.startup_name || 'Your startup',
    },
    { icon: <MessageSquare size={15} />, label: 'Mode', value: 'Text battle' },
    {
      icon: <User size={15} />,
      label: 'Judge',
      value: personaType
        ? (JUDGE_DISPLAY_NAME[personaType as keyof typeof JUDGE_DISPLAY_NAME] ?? personaType)
        : 'Not selected',
    },
    {
      icon: <BarChart3 size={15} />,
      label: 'Difficulty',
      value: difficulty ? DIFFICULTY_LABEL[difficulty] : 'Not selected',
    },
    { icon: <Gauge size={15} />, label: 'Rounds', value: '6 battle rounds' },
  ]

  return (
    <div>
      <SetupStepper current="judge" />
      <PageHeader
        eyebrow="Enter Arena / Choose Your Opponent"
        title="Choose your opponent."
        subtitle="Different judges. Different pressure. Your idea in the spotlight."
      />

      <div className="grid gap-6 lg:grid-cols-[2.1fr_1fr]">
        <div className="flex flex-col gap-7">
          {personas.isLoading && <LoadingState label="Loading judges…" />}
          {personas.isError && (
            <ErrorState error={personas.error} onRetry={() => personas.refetch()} />
          )}

          {personas.data && (
            <div role="radiogroup" aria-label="Choose a judge" className="grid gap-5 sm:grid-cols-3">
              {personas.data.map((persona: JudgePersonaRead) => (
                <JudgeCard
                  key={persona.id}
                  persona={persona}
                  selected={personaType === persona.persona_type}
                  onSelect={() => setPersonaType(persona.persona_type)}
                />
              ))}
            </div>
          )}

          <Card>
            <h2 className="pf-display text-2xl text-text-primary">Choose your difficulty.</h2>
            <p className="mt-1.5 mb-5 text-sm text-text-secondary">
              How hard should the judge push back?
            </p>
            <div
              role="radiogroup"
              aria-label="Choose a difficulty"
              className="flex flex-col gap-3 sm:flex-row"
            >
              {DIFFICULTIES.map((level) => (
                <DifficultyCard
                  key={level}
                  difficulty={level}
                  selected={difficulty === level}
                  onSelect={() => setDifficulty(level)}
                />
              ))}
            </div>
          </Card>

          <div className="flex flex-wrap gap-3">
            <Button variant="secondary" onClick={() => navigate('/arena/new/pitch')}>
              <ArrowLeft size={16} /> Back to pitch
            </Button>
            <Button disabled={!canContinue} onClick={() => navigate('/arena/new/ready')}>
              Continue to ready check <ArrowRight size={16} />
            </Button>
          </div>
        </div>

        <BattleBrief details={details} checklist={checklist} />
      </div>
    </div>
  )
}
