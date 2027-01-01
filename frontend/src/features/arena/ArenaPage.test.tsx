import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { apiClient } from '../../lib/apiClient'
import { queryKeys } from '../../lib/queryKeys'
import { ArenaPage } from './ArenaPage'
import type {
  AnswerActionResponse,
  ConversationReplayResponse,
  JudgeQuestionRead,
  SimulationStateRead,
} from '../../types/api'

const SIMULATION_ID = 'sim-1'

function baseSimulationState(overrides: Partial<SimulationStateRead> = {}): SimulationStateRead {
  return {
    id: SIMULATION_ID,
    status: 'ACTIVE',
    current_phase: 'PITCH_BATTLE',
    difficulty: 'INVESTOR',
    judge_config_version: 'skeptical_vc-v1',
    battle_round_count: 1,
    deal_round_count: 0,
    deal_status: 'NOT_AVAILABLE',
    active_attack_tag: 'Market Size',
    attack_attempts: {},
    completed_attack_tags: [],
    last_answer_quality: null,
    started_at: '2026-01-01T00:00:00Z',
    completed_at: null,
    pitch_id: 'pitch-1',
    persona_type: 'skeptical_vc',
    pitch_snapshot: {
      startup_name: 'StudyPlanner AI',
      problem: 'Students struggle to plan study time.',
      target_users: 'College students',
      solution: 'An AI planner.',
      why_ai: 'It adapts in real time.',
      traction: null,
      competitors: null,
      ask: '$25k',
    },
    ...overrides,
  }
}

function renderArena(queryClient: QueryClient) {
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[`/arena/${SIMULATION_ID}`]}>
        <Routes>
          <Route path="/arena/:simulationId" element={<ArenaPage />} />
          <Route path="/arena/:simulationId/score" element={<div>Score screen</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function newTestClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
}

describe('ArenaPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('renders the primed cached question immediately, before conversation loads', async () => {
    const queryClient = newTestClient()
    const cachedQuestion: JudgeQuestionRead = {
      question: 'Why does this need AI?',
      attack_tag: 'Market Size',
      is_follow_up: false,
      expected_evidence: [],
    }
    queryClient.setQueryData(queryKeys.simulations.state(SIMULATION_ID), baseSimulationState())
    queryClient.setQueryData(queryKeys.simulations.currentQuestion(SIMULATION_ID), cachedQuestion)

    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/conversation')) {
        return new Promise(() => {}) // never resolves — simulate still-loading
      }
      return Promise.resolve(baseSimulationState()) as never
    })

    renderArena(queryClient)

    expect(await screen.findByText('Why does this need AI?')).toBeInTheDocument()
  })

  it('derives the current question from conversation events on a hard refresh', async () => {
    const queryClient = newTestClient()
    const conversation: ConversationReplayResponse = {
      simulation_id: SIMULATION_ID,
      next_after: null,
      events: [
        {
          sequence: 1,
          phase: 'PITCH_BATTLE',
          event_type: 'judge_question',
          role: 'assistant',
          content: 'From the conversation history — why now?',
          round: 1,
          input_mode: null,
          metadata: { attack_tag: 'Why Now', is_follow_up: false },
          created_at: '2026-01-01T00:00:00Z',
        },
      ],
    }
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/conversation')) return Promise.resolve(conversation) as never
      return Promise.resolve(baseSimulationState()) as never
    })

    renderArena(queryClient)

    const matches = await screen.findAllByText('From the conversation history — why now?')
    expect(matches.length).toBeGreaterThan(0)
    expect(screen.getAllByText('Why Now').length).toBeGreaterThan(0)
  })

  it('submits exactly {answer, round} and renders the next question', async () => {
    const queryClient = newTestClient()
    queryClient.setQueryData(queryKeys.simulations.state(SIMULATION_ID), baseSimulationState())
    queryClient.setQueryData(queryKeys.simulations.currentQuestion(SIMULATION_ID), {
      question: 'First question',
      attack_tag: 'Market Size',
      is_follow_up: false,
      expected_evidence: [],
    })

    let postBody: unknown
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/conversation')) {
        return Promise.resolve({ simulation_id: SIMULATION_ID, events: [] }) as never
      }
      return Promise.resolve(baseSimulationState({ battle_round_count: postBody ? 2 : 1 })) as never
    })
    vi.spyOn(apiClient, 'post').mockImplementation((_path: string, body: unknown) => {
      postBody = body
      const response: AnswerActionResponse = {
        simulation: baseSimulationState({ battle_round_count: 2 }),
        judge_question: {
          question: 'Second question',
          attack_tag: 'Moat',
          is_follow_up: false,
          expected_evidence: [],
        },
        pitch_scorecard: null,
      }
      return Promise.resolve(response) as never
    })

    const user = userEvent.setup()
    renderArena(queryClient)

    await screen.findByText('First question')
    await user.type(screen.getByLabelText('Your response'), 'We have real traction.')
    await user.click(screen.getByRole('button', { name: /submit answer/i }))

    await waitFor(() => expect(postBody).toEqual({ answer: 'We have real traction.', round: 1 }))
  })

  it('routes to the scorecard when the answer response includes pitch_scorecard', async () => {
    const queryClient = newTestClient()
    queryClient.setQueryData(queryKeys.simulations.state(SIMULATION_ID), baseSimulationState())
    queryClient.setQueryData(queryKeys.simulations.currentQuestion(SIMULATION_ID), {
      question: 'Final question',
      attack_tag: 'Why Now',
      is_follow_up: false,
      expected_evidence: [],
    })

    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/conversation')) {
        return Promise.resolve({ simulation_id: SIMULATION_ID, events: [] }) as never
      }
      return Promise.resolve(baseSimulationState()) as never
    })
    vi.spyOn(apiClient, 'post').mockResolvedValue({
      simulation: baseSimulationState({ current_phase: 'RETRY', battle_round_count: 6 }),
      judge_question: null,
      pitch_scorecard: { id: 'sc-1', overall_score: '71.00' },
    } as never)

    const user = userEvent.setup()
    renderArena(queryClient)

    await screen.findByText('Final question')
    await user.type(screen.getByLabelText('Your response'), 'Last answer.')
    await user.click(screen.getByRole('button', { name: /submit answer/i }))

    expect(await screen.findByText('Score screen')).toBeInTheDocument()
  })

  it('shows product-native copy and preserves the answer on a 503/504 failure', async () => {
    const queryClient = newTestClient()
    queryClient.setQueryData(queryKeys.simulations.state(SIMULATION_ID), baseSimulationState())
    queryClient.setQueryData(queryKeys.simulations.currentQuestion(SIMULATION_ID), {
      question: 'A question',
      attack_tag: 'Market Size',
      is_follow_up: false,
      expected_evidence: [],
    })

    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/conversation')) {
        return Promise.resolve({ simulation_id: SIMULATION_ID, events: [] }) as never
      }
      return Promise.resolve(baseSimulationState()) as never
    })
    vi.spyOn(apiClient, 'post').mockRejectedValue({
      kind: 'unavailable',
      status: 503,
      message: 'Service Unavailable',
    })

    const user = userEvent.setup()
    renderArena(queryClient)

    await screen.findByText('A question')
    await user.type(screen.getByLabelText('Your response'), 'My real answer.')
    await user.click(screen.getByRole('button', { name: /submit answer/i }))

    expect(await screen.findByText(/your answer was saved/i)).toBeInTheDocument()
    expect(screen.queryByText(/503/)).not.toBeInTheDocument()
    expect(screen.getByLabelText('Your response')).toHaveValue('My real answer.')
  })

  it.each([
    { kind: 'conflict', status: 409, message: 'This round was already played.', again: false },
    { kind: 'validation', status: 422, message: 'Too long.', again: true },
    { kind: 'network', status: null, message: 'Could not reach the server.', again: true },
  ])('does not claim a refused answer was saved ($kind)', async ({ again, ...error }) => {
    const queryClient = newTestClient()
    const get = vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/conversation')) {
        return Promise.resolve({ simulation_id: SIMULATION_ID, events: [] }) as never
      }
      return Promise.resolve(baseSimulationState()) as never
    })
    vi.spyOn(apiClient, 'post').mockRejectedValue(error)

    const user = userEvent.setup()
    renderArena(queryClient)
    await user.type(await screen.findByLabelText('Your response'), 'My answer.')
    const loads = get.mock.calls.length
    await user.click(screen.getByRole('button', { name: /submit answer/i }))

    expect(await screen.findByText(error.message)).toBeInTheDocument()
    expect(screen.queryByText(/was saved/i)).not.toBeInTheDocument()
    expect(Boolean(screen.queryByRole('button', { name: /try again/i }))).toBe(again)
    // The page loads what is really there: state and conversation.
    await waitFor(() => expect(get.mock.calls.length).toBe(loads + 2))
  })

  it('loads every page of a long conversation', async () => {
    const event = (sequence: number, content: string) => ({
      sequence,
      event_type: 'judge_question',
      content,
      round: sequence,
      metadata: {},
    })
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/conversation')) {
        return Promise.resolve({ events: [event(1, 'Old question')], next_after: 1 }) as never
      }
      if (path.endsWith('/conversation?after=1')) {
        return Promise.resolve({ events: [event(2, 'Newest question')], next_after: null }) as never
      }
      return Promise.resolve(baseSimulationState()) as never
    })

    renderArena(newTestClient())

    expect((await screen.findAllByText('Newest question')).length).toBeGreaterThan(0)
  })

  it('redirects to the correct screen when the simulation is no longer in PITCH_BATTLE', async () => {
    const queryClient = newTestClient()
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/conversation')) {
        return Promise.resolve({ simulation_id: SIMULATION_ID, events: [] }) as never
      }
      return Promise.resolve(baseSimulationState({ current_phase: 'RETRY' })) as never
    })

    renderArena(queryClient)

    expect(await screen.findByText('Score screen')).toBeInTheDocument()
  })
})
