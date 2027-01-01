import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { apiClient } from '../../lib/apiClient'
import { RetryPage } from './RetryPage'
import type { ConversationReplayResponse, SimulationStateRead } from '../../types/api'

const SIMULATION_ID = 'sim-1'

function state(overrides: Partial<SimulationStateRead> = {}): SimulationStateRead {
  return {
    id: SIMULATION_ID,
    status: 'ACTIVE',
    current_phase: 'RETRY',
    difficulty: 'INVESTOR',
    judge_config_version: 'skeptical_vc-v1',
    battle_round_count: 6,
    deal_round_count: 0,
    deal_status: 'AVAILABLE',
    active_attack_tag: null,
    attack_attempts: {},
    completed_attack_tags: [],
    last_answer_quality: null,
    started_at: '',
    completed_at: null,
    pitch_id: 'pitch-1',
    persona_type: 'skeptical_vc',
    pitch_snapshot: {
      startup_name: 'StudyPlanner AI',
      problem: 'p',
      target_users: 'u',
      solution: 's',
    },
    ...overrides,
  }
}

const conversation: ConversationReplayResponse = {
  simulation_id: SIMULATION_ID,
  next_after: null,
  events: [
    {
      sequence: 1,
      phase: 'PITCH_BATTLE',
      event_type: 'judge_question',
      role: 'assistant',
      content: 'What is your traction?',
      round: 1,
      input_mode: null,
      metadata: {},
      created_at: null,
    },
    {
      sequence: 2,
      phase: 'PITCH_BATTLE',
      event_type: 'founder_answer',
      role: 'user',
      content: 'We have 500 users.',
      round: 1,
      input_mode: null,
      metadata: {},
      created_at: null,
    },
  ],
}

function newClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
}

function renderRetry(client: QueryClient) {
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/arena/${SIMULATION_ID}/retry`]}>
        <Routes>
          <Route path="/arena/:simulationId/retry" element={<RetryPage />} />
          <Route path="/arena/:simulationId/score" element={<div>Score screen</div>} />
          <Route path="/arena/:simulationId/deal" element={<div>Deal screen</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('RetryPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('sends the real {original_answer, retry_answer} payload and renders feedback', async () => {
    let postBody: unknown
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/conversation')) return Promise.resolve(conversation) as never
      return Promise.resolve(state()) as never
    })
    vi.spyOn(apiClient, 'post').mockImplementation((_path: string, body: unknown) => {
      postBody = body
      return Promise.resolve({
        simulation: state(),
        feedback: { feedback: 'Much stronger.', improved: true, remaining_gap: null },
      }) as never
    })

    const user = userEvent.setup()
    const client = newClient()
    renderRetry(client)

    await screen.findByText('We have 500 users.')
    await user.type(screen.getByLabelText('Improved answer'), '500 users, $10k MRR.')
    await user.click(screen.getByRole('button', { name: /submit improved answer/i }))

    await waitFor(() =>
      expect(postBody).toEqual({
        original_answer: 'We have 500 users.',
        retry_answer: '500 users, $10k MRR.',
      }),
    )
    expect(await screen.findByText('Much stronger.')).toBeInTheDocument()
    expect(screen.getByText('Improved')).toBeInTheDocument()
  })

  it('shows the remaining_gap when the judge says it is not resolved', async () => {
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/conversation')) return Promise.resolve(conversation) as never
      return Promise.resolve(state()) as never
    })
    vi.spyOn(apiClient, 'post').mockResolvedValue({
      simulation: state(),
      feedback: {
        feedback: 'Better, but still vague.',
        improved: false,
        remaining_gap: 'No concrete revenue number yet.',
      },
    } as never)

    const user = userEvent.setup()
    renderRetry(newClient())

    await screen.findByText('We have 500 users.')
    await user.type(screen.getByLabelText('Improved answer'), 'Still vague answer.')
    await user.click(screen.getByRole('button', { name: /submit improved answer/i }))

    expect(await screen.findByText('Not there yet')).toBeInTheDocument()
    expect(screen.getByText('No concrete revenue number yet.')).toBeInTheDocument()
  })

  it('redirects away when the simulation is not in RETRY', async () => {
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/conversation')) return Promise.resolve(conversation) as never
      return Promise.resolve(state({ current_phase: 'DEAL' })) as never
    })

    renderRetry(newClient())

    expect(await screen.findByText('Deal screen')).toBeInTheDocument()
  })
})
