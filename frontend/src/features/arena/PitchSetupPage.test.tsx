import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useSetupWizardStore } from '../../stores/setupWizardStore'
import { TestProviders } from '../../test/TestProviders'
import { PitchSetupPage } from './PitchSetupPage'
import * as pitchHooks from '../pitch/usePitches'

function renderPage() {
  return render(
    <TestProviders>
      <MemoryRouter initialEntries={['/arena/new/pitch']}>
        <Routes>
          <Route path="/arena/new/pitch" element={<PitchSetupPage />} />
          <Route path="/arena/new/judge" element={<div>Judge screen</div>} />
        </Routes>
      </MemoryRouter>
    </TestProviders>,
  )
}

async function fillRequiredFields(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText(/startup name/i), 'StudyPlanner AI')
  await user.type(screen.getByLabelText(/^problem/i), 'Students struggle to plan study time.')
  await user.type(screen.getByLabelText(/target users/i), 'College students')
  await user.type(screen.getByLabelText(/^solution/i), 'An AI planner that adapts daily.')
}

describe('PitchSetupPage', () => {
  beforeEach(() => {
    localStorage.clear()
    useSetupWizardStore.getState().resetSetupWizard()
    vi.restoreAllMocks()
  })

  it('renders the required pitch fields', () => {
    renderPage()
    expect(screen.getByLabelText(/startup name/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/^problem/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/target users/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/^solution/i)).toBeInTheDocument()
  })

  it('blocks submission and shows inline errors when required fields are empty', async () => {
    const createPitch = vi.fn()
    vi.spyOn(pitchHooks, 'useCreatePitch').mockReturnValue({
      mutateAsync: createPitch,
      isPending: false,
      error: null,
    } as unknown as ReturnType<typeof pitchHooks.useCreatePitch>)
    vi.spyOn(pitchHooks, 'useUpdatePitch').mockReturnValue({
      mutateAsync: vi.fn(),
      isPending: false,
      error: null,
    } as unknown as ReturnType<typeof pitchHooks.useUpdatePitch>)

    const user = userEvent.setup()
    renderPage()

    await user.click(screen.getByRole('button', { name: /continue to opponent selection/i }))

    expect(await screen.findAllByText('This field is required.')).toHaveLength(4)
    expect(createPitch).not.toHaveBeenCalled()
  })

  it('creates the pitch, stores pitch_id, and navigates on success', async () => {
    const createPitch = vi.fn().mockResolvedValue({
      id: 'pitch-123',
      user_id: 'u1',
      startup_name: 'StudyPlanner AI',
      problem: 'x',
      target_users: 'x',
      solution: 'x',
      why_ai: null,
      traction: null,
      competitors: null,
      ask: null,
      created_at: '',
      updated_at: '',
    })
    vi.spyOn(pitchHooks, 'useCreatePitch').mockReturnValue({
      mutateAsync: createPitch,
      isPending: false,
      error: null,
    } as unknown as ReturnType<typeof pitchHooks.useCreatePitch>)
    vi.spyOn(pitchHooks, 'useUpdatePitch').mockReturnValue({
      mutateAsync: vi.fn(),
      isPending: false,
      error: null,
    } as unknown as ReturnType<typeof pitchHooks.useUpdatePitch>)

    const user = userEvent.setup()
    renderPage()
    await fillRequiredFields(user)
    await user.click(screen.getByRole('button', { name: /continue to opponent selection/i }))

    await waitFor(() => expect(createPitch).toHaveBeenCalled())
    await screen.findByText('Judge screen')
    expect(useSetupWizardStore.getState().pitchId).toBe('pitch-123')
  })
})
