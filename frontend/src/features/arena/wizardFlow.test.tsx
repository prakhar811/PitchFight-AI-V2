import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useSetupWizardStore } from '../../stores/setupWizardStore'
import { JudgeSelectionPage } from './JudgeSelectionPage'
import { PitchSetupPage } from './PitchSetupPage'
import * as pitchHooks from '../pitch/usePitches'
import * as personaHooks from './useJudgePersonas'

function renderWizard() {
  return render(
    <MemoryRouter initialEntries={['/arena/new/pitch']}>
      <Routes>
        <Route path="/arena/new/pitch" element={<PitchSetupPage />} />
        <Route path="/arena/new/judge" element={<JudgeSelectionPage />} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('setup wizard back-navigation', () => {
  beforeEach(() => {
    localStorage.clear()
    useSetupWizardStore.getState().resetSetupWizard()
    vi.restoreAllMocks()
    vi.spyOn(personaHooks, 'useJudgePersonas').mockReturnValue({
      data: [],
      isLoading: false,
      isError: false,
      refetch: vi.fn(),
    } as unknown as ReturnType<typeof personaHooks.useJudgePersonas>)
  })

  it('preserves filled pitch fields when navigating forward then back', async () => {
    const createPitch = vi.fn().mockResolvedValue({
      id: 'pitch-1',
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
    renderWizard()

    await user.type(screen.getByLabelText(/startup name/i), 'StudyPlanner AI')
    await user.type(screen.getByLabelText(/^problem/i), 'Students struggle to plan study time.')
    await user.type(screen.getByLabelText(/target users/i), 'College students')
    await user.type(screen.getByLabelText(/^solution/i), 'An AI planner that adapts daily.')

    await user.click(screen.getByRole('button', { name: /continue to opponent selection/i }))
    await screen.findByRole('button', { name: /continue to ready check/i })

    // Back to pitch — the store's persisted draft should repopulate the form.
    await user.click(screen.getByRole('button', { name: /back to pitch/i }))

    expect(await screen.findByLabelText(/startup name/i)).toHaveValue('StudyPlanner AI')
    expect(useSetupWizardStore.getState().pitchId).toBe('pitch-1')
  })
})
