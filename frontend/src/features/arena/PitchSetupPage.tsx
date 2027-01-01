import { useState } from 'react'
import { ArrowRight, Sparkles } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { BattleBrief, type ChecklistItem } from '../../components/BattleBrief'
import { Button } from '../../components/Button'
import { Card } from '../../components/Card'
import { ErrorState } from '../../components/ErrorState'
import { PageHeader } from '../../components/PageHeader'
import { SetupStepper } from '../../components/SetupStepper'
import { fieldErrorsFromApiError } from '../../lib/apiError'
import { PitchForm } from '../pitch/PitchForm'
import { REQUIRED_PITCH_FIELDS } from '../pitch/pitchFields'
import { useCreatePitch, useUpdatePitch } from '../pitch/usePitches'
import { SAMPLE_PITCH } from '../pitch/samplePitch'
import { useSetupWizardStore } from '../../stores/setupWizardStore'
import type { PitchCreate } from '../../types/api'

const EMPTY_PITCH: PitchCreate = {
  startup_name: '',
  problem: '',
  target_users: '',
  solution: '',
  why_ai: '',
  traction: '',
  competitors: '',
  ask: '',
}

function validate(values: PitchCreate): Record<string, string> {
  const errors: Record<string, string> = {}
  for (const key of REQUIRED_PITCH_FIELDS) {
    if (!values[key]?.trim()) {
      errors[key] = 'This field is required.'
    }
  }
  return errors
}

export function PitchSetupPage() {
  const navigate = useNavigate()
  const { pitchId, pitchDraft, setPitchId, setPitchDraft } = useSetupWizardStore()
  const [values, setValues] = useState<PitchCreate>(pitchDraft ?? EMPTY_PITCH)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [submitted, setSubmitted] = useState(false)

  const createPitch = useCreatePitch()
  const updatePitch = useUpdatePitch()
  const pending = createPitch.isPending || updatePitch.isPending
  const mutationError = createPitch.error ?? updatePitch.error

  function handleChange(key: keyof PitchCreate, value: string) {
    setValues((prev) => ({ ...prev, [key]: value }))
    if (submitted) setErrors(validate({ ...values, [key]: value }))
  }

  function handleUseSample() {
    setValues(SAMPLE_PITCH)
    if (submitted) setErrors({})
  }

  async function handleSubmit() {
    setSubmitted(true)
    const validationErrors = validate(values)
    setErrors(validationErrors)
    if (Object.keys(validationErrors).length > 0) return

    try {
      if (pitchId) {
        await updatePitch.mutateAsync({ pitchId, payload: values })
      } else {
        const pitch = await createPitch.mutateAsync(values)
        setPitchId(pitch.id)
      }
      setPitchDraft(values)
      navigate('/arena/new/judge')
    } catch (error) {
      setErrors((prev) => ({ ...prev, ...fieldErrorsFromApiError(error) }))
    }
  }

  const checklist: ChecklistItem[] = [
    { label: 'Startup name', done: Boolean(values.startup_name.trim()) },
    { label: 'Problem', done: Boolean(values.problem.trim()) },
    { label: 'Target users', done: Boolean(values.target_users.trim()) },
    { label: 'Solution', done: Boolean(values.solution.trim()) },
    {
      label: 'Supporting detail (optional)',
      done: Boolean(
        values.why_ai?.trim() || values.traction?.trim() || values.competitors?.trim() || values.ask?.trim(),
      ),
    },
  ]

  return (
    // Below lg: normal block flow, page scrolls naturally (unchanged).
    // At lg+: a fixed-height column — header/stepper/title never move,
    // and only the Pitch Form card's own body scrolls internally. This
    // only resolves because AppShell's <main> now gives this route a real
    // bounded height to work with (see AppShell.tsx).
    <div className="lg:flex lg:h-full lg:flex-col">
      <div className="shrink-0">
        <SetupStepper current="pitch" />
        <PageHeader
          eyebrow="Enter Arena / Build Your Pitch"
          title="Build your pitch."
          subtitle="Give the judge enough to work with — every field becomes ammunition, for you or against you."
          action={
            <Button variant="secondary" onClick={handleUseSample} type="button">
              <Sparkles size={16} /> Use sample pitch
            </Button>
          }
        />
      </div>

      <div className="grid gap-6 lg:min-h-0 lg:flex-1 lg:grid-cols-[2.1fr_1fr]">
        {/* ---------------------------- pitch form card --------------------------- */}
        <Card
          padding="none"
          className="relative flex flex-col overflow-hidden lg:min-h-0"
        >
          {/* Subtle ambient glow — surface hierarchy cue, not a light source. */}
          <div
            aria-hidden
            className="pointer-events-none absolute -top-20 -right-20 h-64 w-64 rounded-full bg-red-500/[0.06] blur-3xl"
          />

          <div className="pf-scroll relative min-h-0 flex-1 overflow-y-auto px-6 py-6 sm:px-8 sm:py-7 lg:px-8">
            <PitchForm values={values} errors={errors} onChange={handleChange} />
          </div>

          {/* Sticky-inside-the-card footer: error state + CTA never scroll
              out of view, separated by a soft top border + fade. */}
          <div className="relative shrink-0 border-t border-border-subtle bg-gradient-to-t from-surface via-surface to-surface/70 px-6 py-5 sm:px-8">
            {mutationError && (
              <div className="mb-4">
                <ErrorState
                  error={mutationError}
                  fallbackMessage={
                    Object.keys(fieldErrorsFromApiError(mutationError)).length > 0
                      ? 'Some fields need a change before your pitch can be saved.'
                      : "Couldn't save your pitch — check your connection and try again."
                  }
                />
              </div>
            )}
            <div className="flex justify-end">
              <Button onClick={handleSubmit} disabled={pending} size="lg">
                {pending ? 'Saving…' : 'Continue to opponent selection'}
                {!pending && <ArrowRight size={18} />}
              </Button>
            </div>
          </div>
        </Card>

        {/* Battle Brief — CSS Grid's default `align-items: stretch` gives
            it the same bounded row height as the form card at lg+ (no
            explicit height needed), so it stays fully in view without
            clipping its own content. */}
        <BattleBrief checklist={checklist}>
          <p className="border-t border-border-subtle pt-4 text-xs leading-relaxed text-text-tertiary">
            Only the first four fields are required — the rest give the judge more to interrogate.
          </p>
        </BattleBrief>
      </div>
    </div>
  )
}
