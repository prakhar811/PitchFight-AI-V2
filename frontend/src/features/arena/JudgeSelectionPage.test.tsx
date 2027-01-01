import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useSetupWizardStore } from '../../stores/setupWizardStore'
import { JudgeSelectionPage } from './JudgeSelectionPage'
import * as personaHooks from './useJudgePersonas'

const PERSONAS = [
  {
    id: 'p1',
    persona_type: 'skeptical_vc',
    name: 'Skeptical VC',
    description: 'A direct, ROI-focused investor.',
    config_key: 'skeptical_vc',
    active: true,
    created_at: '',
    updated_at: '',
  },
  {
    id: 'p2',
    persona_type: 'technical_judge',
    name: 'Technical Judge',
    description: 'A precise, systems-minded evaluator.',
    config_key: 'technical_judge',
    active: true,
    created_at: '',
    updated_at: '',
  },
  {
    id: 'p3',
    persona_type: 'hackathon_judge',
    name: 'Hackathon Judge',
    description: 'A fast-paced, demo-focused judge.',
    config_key: 'hackathon_judge',
    active: true,
    created_at: '',
    updated_at: '',
  },
]

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/arena/new/judge']}>
      <Routes>
        <Route path="/arena/new/pitch" element={<div>Pitch screen</div>} />
        <Route path="/arena/new/judge" element={<JudgeSelectionPage />} />
        <Route path="/arena/new/ready" element={<div>Ready screen</div>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('JudgeSelectionPage', () => {
  beforeEach(() => {
    localStorage.clear()
    useSetupWizardStore.getState().resetSetupWizard()
    vi.restoreAllMocks()
    vi.spyOn(personaHooks, 'useJudgePersonas').mockReturnValue({
      data: PERSONAS,
      isLoading: false,
      isError: false,
      refetch: vi.fn(),
    } as unknown as ReturnType<typeof personaHooks.useJudgePersonas>)
  })

  it('redirects to pitch setup when no pitch_id exists yet', () => {
    renderPage()
    expect(screen.getByText('Pitch screen')).toBeInTheDocument()
  })

  it('renders the three canonical personas once a pitch exists', () => {
    useSetupWizardStore.getState().setPitchId('pitch-1')
    renderPage()
    expect(screen.getByText('The Skeptical VC')).toBeInTheDocument()
    expect(screen.getByText('The Technical Judge')).toBeInTheDocument()
    expect(screen.getByText('The Hackathon Judge')).toBeInTheDocument()
  })

  it('disables continue until a judge and difficulty are both selected, then updates the store', async () => {
    useSetupWizardStore.getState().setPitchId('pitch-1')
    const user = userEvent.setup()
    renderPage()

    const continueButton = screen.getByRole('button', { name: /continue to ready check/i })
    expect(continueButton).toBeDisabled()

    await user.click(screen.getByText('The Skeptical VC'))
    expect(continueButton).toBeDisabled()

    await user.click(screen.getByText('Boardroom'))
    expect(continueButton).toBeEnabled()

    expect(useSetupWizardStore.getState().personaType).toBe('skeptical_vc')
    expect(useSetupWizardStore.getState().difficulty).toBe('INVESTOR')

    await user.click(continueButton)
    expect(await screen.findByText('Ready screen')).toBeInTheDocument()
  })
})
