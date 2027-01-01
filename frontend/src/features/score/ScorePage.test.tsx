import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { apiClient } from '../../lib/apiClient'
import { ScorePage } from './ScorePage'
import type { DealStatus, ScorecardListResponse, SimulationStateRead } from '../../types/api'

const SIMULATION_ID = 'sim-1'

function state(dealStatus: DealStatus): SimulationStateRead {
  return {
    id: SIMULATION_ID,
    status: 'ACTIVE',
    current_phase: 'RETRY',
    difficulty: 'INVESTOR',
    judge_config_version: 'skeptical_vc-v1',
    battle_round_count: 6,
    deal_round_count: 0,
    deal_status: dealStatus,
    active_attack_tag: null,
    attack_attempts: {},
    completed_attack_tags: [],
    last_answer_quality: null,
    started_at: '',
    completed_at: null,
    pitch_id: 'pitch-1',
    persona_type: 'skeptical_vc',
    pitch_snapshot: { startup_name: 'StudyPlanner AI', problem: 'p', target_users: 'u', solution: 's' },
  }
}

const scorecards: ScorecardListResponse = {
  pitch: {
    id: 'sc-pitch',
    simulation_session_id: SIMULATION_ID,
    scorecard_type: 'PITCH',
    overall_score: '71.00',
    overall_label: 'Strong',
    rubric_version: 'v1',
    basis: null,
    dimensions: {
      clarity: { score: 78, weight: 15, reason: 'Clear.', evidence: [] },
      problem_understanding: { score: 74, weight: 15, reason: 'Good.', evidence: [] },
      market_awareness: { score: 60, weight: 15, reason: 'OK.', evidence: [] },
      differentiation: { score: 72, weight: 20, reason: 'Fine.', evidence: [] },
      business_model: { score: 68, weight: 20, reason: 'Fine.', evidence: [] },
      objection_handling: { score: 55, weight: 15, reason: 'Weak.', evidence: [] },
    },
    strengths: [],
    weaknesses: [],
    feedback: 'Solid pass overall.',
    coaching: null,
    created_at: '',
    updated_at: '',
  },
  deal: null,
  final: null,
}

function newClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
}

function renderScore(client: QueryClient) {
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/arena/${SIMULATION_ID}/score`]}>
        <Routes>
          <Route path="/arena/:simulationId/score" element={<ScorePage />} />
          <Route path="/arena/:simulationId/deal" element={<div>Deal screen</div>} />
          <Route path="/arena/:simulationId/report" element={<div>Report screen</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('ScorePage', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    // Force CountUpNumber's reduced-motion path so the score renders its
    // final value immediately instead of animating over ~700ms.
    vi.spyOn(window, 'matchMedia').mockReturnValue({ matches: true } as MediaQueryList)
  })

  it('renders the real 6 pitch dimensions plus overall score and label', async () => {
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/scorecards')) return Promise.resolve(scorecards) as never
      return Promise.resolve(state('NOT_AVAILABLE')) as never
    })

    renderScore(newClient())

    expect((await screen.findAllByText('Clarity')).length).toBeGreaterThan(0)
    expect(screen.getAllByText('Problem Understanding').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Market Awareness').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Differentiation').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Business Model').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Objection Handling').length).toBeGreaterThan(0)
    expect(screen.getByText('Strong')).toBeInTheDocument()
    expect(screen.getByText('71')).toBeInTheDocument()
  })

  it('shows "Enter negotiation" when deal_status is AVAILABLE', async () => {
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/scorecards')) return Promise.resolve(scorecards) as never
      return Promise.resolve(state('AVAILABLE')) as never
    })

    const user = userEvent.setup()
    renderScore(newClient())

    const button = await screen.findByRole('button', { name: /enter negotiation/i })
    expect(screen.queryByRole('button', { name: /^finish$/i })).not.toBeInTheDocument()
    await user.click(button)
    expect(await screen.findByText('Deal screen')).toBeInTheDocument()
  })

  it('says what would have opened the Deal Room', async () => {
    const needed = ['a pitch score of at least 40', 'direct answers to at least half of the questions']
    const closed = {
      ...scorecards,
      pitch: { ...scorecards.pitch!, coaching: { deal_eligibility: { eligible: false, needed } } },
    }
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/scorecards')) return Promise.resolve(closed) as never
      return Promise.resolve(state('NOT_AVAILABLE')) as never
    })

    renderScore(newClient())

    expect(
      await screen.findByText(
        'To open the Deal Room next time, you need a pitch score of at least 40 and direct answers to at least half of the questions.',
      ),
    ).toBeInTheDocument()
  })

  it('shows "Finish" and completes the simulation when deal is unavailable', async () => {
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/scorecards')) return Promise.resolve(scorecards) as never
      return Promise.resolve(state('NOT_AVAILABLE')) as never
    })
    let completeCalled = false
    vi.spyOn(apiClient, 'post').mockImplementation(() => {
      completeCalled = true
      return Promise.resolve({
        simulation: state('SKIPPED'),
        final_scorecard: { ...scorecards.pitch, scorecard_type: 'FINAL' },
        already_completed: false,
      }) as never
    })

    const user = userEvent.setup()
    renderScore(newClient())

    const button = await screen.findByRole('button', { name: /^finish$/i })
    expect(screen.queryByRole('button', { name: /enter negotiation/i })).not.toBeInTheDocument()
    await user.click(button)

    await waitFor(() => expect(completeCalled).toBe(true))
    expect(await screen.findByText('Report screen')).toBeInTheDocument()
  })

  it('always offers "Retry an answer" while in RETRY', async () => {
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/scorecards')) return Promise.resolve(scorecards) as never
      return Promise.resolve(state('NOT_AVAILABLE')) as never
    })

    renderScore(newClient())

    expect(await screen.findByRole('button', { name: /retry an answer/i })).toBeInTheDocument()
  })
})
