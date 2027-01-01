import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useSetupWizardStore } from '../../stores/setupWizardStore'
import { TestProviders } from '../../test/TestProviders'
import { ReadyCheckPage } from './ReadyCheckPage'
import * as pitchHooks from '../pitch/usePitches'
import * as startHooks from './useStartSimulation'

const DRAFT = {
  startup_name: 'StudyPlanner AI',
  problem: 'Students struggle to plan study time.',
  target_users: 'College students',
  solution: 'An AI planner that adapts daily.',
  why_ai: '',
  traction: '',
  competitors: '',
  ask: '',
}

function renderPage() {
  return render(
    <TestProviders>
      <MemoryRouter initialEntries={['/arena/new/ready']}>
        <Routes>
          <Route path="/arena/new/pitch" element={<div>Pitch screen</div>} />
          <Route path="/arena/new/judge" element={<div>Judge screen</div>} />
          <Route path="/arena/new/ready" element={<ReadyCheckPage />} />
          <Route path="/arena/:simulationId" element={<div>Arena screen</div>} />
        </Routes>
      </MemoryRouter>
    </TestProviders>,
  )
}

function fillWizard() {
  const store = useSetupWizardStore.getState()
  store.setPitchId('pitch-1')
  store.setPitchDraft(DRAFT)
  store.setPersonaType('skeptical_vc')
  store.setDifficulty('INVESTOR')
}

describe('ReadyCheckPage', () => {
  beforeEach(() => {
    localStorage.clear()
    useSetupWizardStore.getState().resetSetupWizard()
    vi.restoreAllMocks()
    vi.spyOn(pitchHooks, 'useGetPitch').mockReturnValue({
      data: undefined,
      isLoading: false,
    } as unknown as ReturnType<typeof pitchHooks.useGetPitch>)
  })

  it('redirects to the earliest incomplete step when the wizard is incomplete', () => {
    renderPage()
    expect(screen.getByText('Pitch screen')).toBeInTheDocument()
  })

  it('redirects to judge selection when pitch is done but judge/difficulty are not', () => {
    useSetupWizardStore.getState().setPitchId('pitch-1')
    useSetupWizardStore.getState().setPitchDraft(DRAFT)
    renderPage()
    expect(screen.getByText('Judge screen')).toBeInTheDocument()
  })

  it('displays the accumulated setup once the wizard is complete', () => {
    fillWizard()
    vi.spyOn(startHooks, 'useStartSimulation').mockReturnValue({
      mutateAsync: vi.fn(),
      isPending: false,
      error: null,
    } as unknown as ReturnType<typeof startHooks.useStartSimulation>)

    renderPage()
    expect(screen.getByText('StudyPlanner AI')).toBeInTheDocument()
    expect(screen.getAllByText('Boardroom').length).toBeGreaterThan(0)
    expect(screen.getByText('6 rounds')).toBeInTheDocument()
  })

  it('sends the exact StartSimulationRequest payload and routes to the arena on success', async () => {
    fillWizard()
    const mutateAsync = vi.fn().mockResolvedValue({
      simulation: { id: 'sim-1' },
      judge_question: { question: 'q', attack_tag: 't', is_follow_up: false, expected_evidence: [] },
    })
    vi.spyOn(startHooks, 'useStartSimulation').mockReturnValue({
      mutateAsync,
      isPending: false,
      error: null,
    } as unknown as ReturnType<typeof startHooks.useStartSimulation>)

    const user = userEvent.setup()
    renderPage()
    await user.click(screen.getByRole('button', { name: /start battle/i }))

    expect(mutateAsync).toHaveBeenCalledWith({
      pitch_id: 'pitch-1',
      persona_type: 'skeptical_vc',
      difficulty: 'INVESTOR',
    })
    expect(await screen.findByText('Arena screen')).toBeInTheDocument()
  })

  it('shows product-native copy for a 503 without any raw status text', () => {
    fillWizard()
    vi.spyOn(startHooks, 'useStartSimulation').mockReturnValue({
      mutateAsync: vi.fn(),
      isPending: false,
      error: { kind: 'unavailable', status: 503, message: 'Service Unavailable' },
    } as unknown as ReturnType<typeof startHooks.useStartSimulation>)

    renderPage()
    expect(screen.getByText(/entering the arena/i)).toBeInTheDocument()
    expect(screen.queryByText(/503/)).not.toBeInTheDocument()
  })

  it('shows product-native copy for a 504 without any raw status text', () => {
    fillWizard()
    vi.spyOn(startHooks, 'useStartSimulation').mockReturnValue({
      mutateAsync: vi.fn(),
      isPending: false,
      error: { kind: 'timeout', status: 504, message: 'Gateway Timeout' },
    } as unknown as ReturnType<typeof startHooks.useStartSimulation>)

    renderPage()
    expect(screen.getByText(/your setup is safe/i)).toBeInTheDocument()
    expect(screen.queryByText(/504/)).not.toBeInTheDocument()
  })
})
