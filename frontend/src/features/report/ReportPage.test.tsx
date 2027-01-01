import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { apiClient } from '../../lib/apiClient'
import { ReportPage } from './ReportPage'
import type { ScorecardListResponse, ScorecardRead, SimulationStateRead } from '../../types/api'

const SIMULATION_ID = 'sim-1'

function state(): SimulationStateRead {
  return {
    id: SIMULATION_ID,
    status: 'COMPLETED',
    current_phase: 'COMPLETED',
    difficulty: 'INVESTOR',
    judge_config_version: 'skeptical_vc-v1',
    battle_round_count: 6,
    deal_round_count: 1,
    deal_status: 'COMPLETED',
    active_attack_tag: null,
    attack_attempts: {},
    completed_attack_tags: [],
    last_answer_quality: null,
    started_at: '',
    completed_at: '2026-01-01T01:00:00Z',
    pitch_id: 'pitch-1',
    persona_type: 'skeptical_vc',
    pitch_snapshot: { startup_name: 'StudyPlanner AI', problem: 'p', target_users: 'u', solution: 's' },
  }
}

const pitchScorecard: ScorecardRead = {
  id: 'sc-pitch',
  simulation_session_id: SIMULATION_ID,
  scorecard_type: 'PITCH',
  overall_score: '71.00',
  overall_label: 'Strong',
  rubric_version: 'v1',
  basis: null,
  dimensions: {
    clarity: { score: 78, weight: 15, reason: 'x', evidence: [] },
    problem_understanding: { score: 74, weight: 15, reason: 'x', evidence: [] },
    market_awareness: { score: 60, weight: 15, reason: 'x', evidence: [] },
    differentiation: { score: 72, weight: 20, reason: 'x', evidence: [] },
    business_model: { score: 68, weight: 20, reason: 'x', evidence: [] },
    objection_handling: { score: 55, weight: 15, reason: 'x', evidence: [] },
  },
  strengths: [],
  weaknesses: [],
  feedback: 'Solid pitch.',
  coaching: null,
  created_at: '',
  updated_at: '',
}

const dealScorecard: ScorecardRead = {
  ...pitchScorecard,
  id: 'sc-deal',
  scorecard_type: 'DEAL',
  overall_score: '62.00',
  dimensions: {
    anchoring: { score: 64, weight: 16.6, reason: 'x', evidence: [] },
    evidence: { score: 62, weight: 16.6, reason: 'x', evidence: [] },
    concession_control: { score: 60, weight: 16.6, reason: 'x', evidence: [] },
    alternatives: { score: 58, weight: 16.6, reason: 'x', evidence: [] },
    value_articulation: { score: 66, weight: 16.6, reason: 'x', evidence: [] },
    closing: { score: 61, weight: 16.6, reason: 'x', evidence: [] },
  },
  feedback: 'Held valuation well.',
}

function newClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } })
}

function renderReport(client: QueryClient) {
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/arena/${SIMULATION_ID}/report`]}>
        <Routes>
          <Route path="/arena/:simulationId/report" element={<ReportPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('ReportPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    vi.spyOn(window, 'matchMedia').mockReturnValue({ matches: true } as MediaQueryList)
  })

  it('shows 100% pitch contribution for a PITCH_ONLY final scorecard', async () => {
    const scorecards: ScorecardListResponse = {
      pitch: pitchScorecard,
      deal: null,
      final: {
        ...pitchScorecard,
        id: 'sc-final',
        scorecard_type: 'FINAL',
        basis: 'PITCH_ONLY',
        overall_score: '71.00',
        dimensions: {
          pitch: { score: 71, weight: 100, reason: 'x', evidence: [] },
        },
      },
    }
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/scorecards')) return Promise.resolve(scorecards) as never
      return Promise.resolve(state()) as never
    })

    renderReport(newClient())

    expect(await screen.findByText('71')).toBeInTheDocument()
    expect(screen.getByText(/100% \(the deal phase was skipped/i)).toBeInTheDocument()
    expect(screen.queryByText('Deal dimensions')).not.toBeInTheDocument()
  })

  it('shows the 60/40 pitch+deal weighting and both dimension sets for PITCH_AND_DEAL', async () => {
    const scorecards: ScorecardListResponse = {
      pitch: pitchScorecard,
      deal: dealScorecard,
      final: {
        ...pitchScorecard,
        id: 'sc-final',
        scorecard_type: 'FINAL',
        basis: 'PITCH_AND_DEAL',
        overall_score: '67.50',
        dimensions: {
          pitch: { score: 71, weight: 60, reason: 'x', evidence: [] },
          deal: { score: 62, weight: 40, reason: 'x', evidence: [] },
        },
      },
    }
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/scorecards')) return Promise.resolve(scorecards) as never
      return Promise.resolve(state()) as never
    })

    renderReport(newClient())

    expect((await screen.findAllByText('68')).length).toBeGreaterThan(0)
    expect(screen.getByText(/Pitch Score — 60%/)).toBeInTheDocument()
    expect(screen.getByText(/Deal Score — 40%/)).toBeInTheDocument()
    expect(screen.getByText('Deal dimensions')).toBeInTheDocument()
    expect(screen.getByText('Anchoring')).toBeInTheDocument()
    expect(screen.getByText('Closing')).toBeInTheDocument()
  })
})
