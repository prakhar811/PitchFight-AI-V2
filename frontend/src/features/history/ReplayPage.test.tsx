import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { apiClient } from '../../lib/apiClient'
import { ReplayPage } from './ReplayPage'
import type { ConversationReplayResponse, ScorecardListResponse, SimulationStateRead } from '../../types/api'

const SIMULATION_ID = 'sim-1'

function state(overrides: Partial<SimulationStateRead> = {}): SimulationStateRead {
  return {
    id: SIMULATION_ID,
    status: 'COMPLETED',
    current_phase: 'COMPLETED',
    difficulty: 'INVESTOR',
    judge_config_version: 'skeptical_vc-v1',
    battle_round_count: 6,
    deal_round_count: 0,
    deal_status: 'SKIPPED',
    active_attack_tag: null,
    attack_attempts: {},
    completed_attack_tags: [],
    last_answer_quality: null,
    started_at: '',
    completed_at: '2026-01-01T01:00:00Z',
    pitch_id: 'pitch-1',
    persona_type: 'skeptical_vc',
    pitch_snapshot: { startup_name: 'StudyPlanner AI', problem: 'p', target_users: 'u', solution: 's' },
    ...overrides,
  }
}

function newClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } })
}

function renderReplay(client: QueryClient) {
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/history/${SIMULATION_ID}`]}>
        <Routes>
          <Route path="/history/:simulationId" element={<ReplayPage />} />
          <Route path="/arena/:simulationId/deal" element={<div>Live deal screen</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('ReplayPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    vi.spyOn(window, 'matchMedia').mockReturnValue({ matches: true } as MediaQueryList)
  })

  it('renders the full conversation in sequence order with a final score', async () => {
    const conversation: ConversationReplayResponse = {
      simulation_id: SIMULATION_ID,
      next_after: null,
      events: [
        {
          sequence: 1,
          phase: 'PITCH_BATTLE',
          event_type: 'judge_question',
          role: 'assistant',
          content: 'First question',
          round: 1,
          input_mode: null,
          metadata: {},
          created_at: '2026-01-01T00:00:00Z',
        },
        {
          sequence: 2,
          phase: 'PITCH_BATTLE',
          event_type: 'founder_answer',
          role: 'user',
          content: 'First answer',
          round: 1,
          input_mode: null,
          metadata: {},
          created_at: '2026-01-01T00:01:00Z',
        },
      ],
    }
    const scorecards: ScorecardListResponse = {
      pitch: null,
      deal: null,
      final: {
        id: 'sc-final',
        simulation_session_id: SIMULATION_ID,
        scorecard_type: 'FINAL',
        overall_score: '71.00',
        overall_label: 'Strong',
        rubric_version: 'v1',
        basis: 'PITCH_ONLY',
        dimensions: { pitch: { score: 71, weight: 100, reason: 'x', evidence: [] } },
        strengths: [],
        weaknesses: [],
        feedback: null,
        coaching: null,
        created_at: '',
        updated_at: '',
      },
    }

    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/conversation')) return Promise.resolve(conversation) as never
      if (path.endsWith('/scorecards')) return Promise.resolve(scorecards) as never
      return Promise.resolve(state()) as never
    })

    renderReplay(newClient())

    const questionEl = await screen.findByText('First question')
    const answerEl = await screen.findByText('First answer')
    // sequence order: question (1) must precede answer (2) in the DOM.
    expect(
      questionEl.compareDocumentPosition(answerEl) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
    expect(screen.getByText('71')).toBeInTheDocument()
  })

  it('redirects an ACTIVE simulation back into the live session instead of a fake replay', async () => {
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/conversation')) {
        return Promise.resolve({ simulation_id: SIMULATION_ID, events: [] }) as never
      }
      if (path.endsWith('/scorecards')) {
        return Promise.resolve({ pitch: null, deal: null, final: null }) as never
      }
      return Promise.resolve(state({ status: 'ACTIVE', current_phase: 'DEAL' })) as never
    })

    renderReplay(newClient())

    expect(await screen.findByText('Live deal screen')).toBeInTheDocument()
  })
})
