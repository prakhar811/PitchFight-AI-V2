import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { apiClient } from '../../lib/apiClient'
import { DealPage } from './DealPage'
import type { ConversationReplayResponse, SimulationStateRead } from '../../types/api'

const SIMULATION_ID = 'sim-1'

function state(overrides: Partial<SimulationStateRead> = {}): SimulationStateRead {
  return {
    id: SIMULATION_ID,
    status: 'ACTIVE',
    current_phase: 'DEAL',
    difficulty: 'INVESTOR',
    judge_config_version: 'skeptical_vc-v1',
    battle_round_count: 6,
    deal_round_count: 1,
    deal_status: 'AVAILABLE',
    active_attack_tag: null,
    attack_attempts: {},
    completed_attack_tags: [],
    last_answer_quality: null,
    started_at: '',
    completed_at: null,
    pitch_id: 'pitch-1',
    persona_type: 'skeptical_vc',
    pitch_snapshot: { startup_name: 'StudyPlanner AI', problem: 'p', target_users: 'u', solution: 's' },
    ...overrides,
  }
}

const emptyConversation: ConversationReplayResponse = { simulation_id: SIMULATION_ID, next_after: null, events: [] }

function newClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
}

function renderDeal(client: QueryClient) {
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/arena/${SIMULATION_ID}/deal`]}>
        <Routes>
          <Route path="/arena/:simulationId/deal" element={<DealPage />} />
          <Route path="/arena/:simulationId/report" element={<div>Report screen</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('DealPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('sends a message and renders the judge response', async () => {
    const events: ConversationReplayResponse['events'] = []
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/conversation')) {
        return Promise.resolve({ simulation_id: SIMULATION_ID, events: [...events] }) as never
      }
      return Promise.resolve(state()) as never
    })
    let postBody: unknown
    vi.spyOn(apiClient, 'post').mockImplementation((_path: string, body: unknown) => {
      postBody = body
      const typedBody = body as { message: string }
      events.push(
        {
          sequence: events.length + 1,
          phase: 'DEAL',
          event_type: 'founder_deal_message',
          role: 'user',
          content: typedBody.message,
          round: 1,
          input_mode: null,
          metadata: {},
          created_at: null,
        },
        {
          sequence: events.length + 2,
          phase: 'DEAL',
          event_type: 'judge_deal_response',
          role: 'assistant',
          content: 'Show me more traction first.',
          round: 1,
          input_mode: null,
          metadata: { negotiation_tag: 'equity' },
          created_at: null,
        },
      )
      return Promise.resolve({
        simulation: state({ deal_round_count: 1 }),
        judge_response: {
          response: 'Show me more traction first.',
          decision: 'REJECT',
          terms: null,
          negotiation_tag: 'equity',
        },
        deal_scorecard: null,
        final_scorecard: null,
      }) as never
    })

    const user = userEvent.setup()
    renderDeal(newClient())

    await screen.findByLabelText('Your message')
    await user.type(screen.getByLabelText('Your message'), 'We want $500k at a $5M cap.')
    await user.click(screen.getByRole('button', { name: /^send$/i }))

    await waitFor(() =>
      expect(postBody).toEqual({ message: 'We want $500k at a $5M cap.', finalize: false, round: 2 }),
    )
    expect(await screen.findByText('Show me more traction first.')).toBeInTheDocument()
    expect(screen.getByText('equity')).toBeInTheDocument()
  })

  it('finalizes and routes to the report on success', async () => {
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/conversation')) return Promise.resolve(emptyConversation) as never
      return Promise.resolve(state()) as never
    })
    vi.spyOn(apiClient, 'post').mockResolvedValue({
      simulation: state({ current_phase: 'COMPLETED', status: 'COMPLETED' }),
      judge_response: {
        response: 'Deal.',
        decision: 'ACCEPT',
        terms: { amount: '25000', equity_percent: '6' },
        negotiation_tag: null,
      },
      deal_scorecard: { overall_score: '60.00' },
      final_scorecard: { overall_score: '68.00' },
    } as never)

    const user = userEvent.setup()
    renderDeal(newClient())

    await screen.findByLabelText('Your message')
    await user.type(screen.getByLabelText('Your message'), "Let's lock it in.")
    await user.click(screen.getByRole('button', { name: /finalize negotiation/i }))

    expect(await screen.findByText('Report screen')).toBeInTheDocument()
  })

  it('preserves the message and shows product-native copy on a finalize failure', async () => {
    vi.spyOn(apiClient, 'get').mockImplementation((path: string) => {
      if (path.endsWith('/conversation')) return Promise.resolve(emptyConversation) as never
      return Promise.resolve(state()) as never
    })
    vi.spyOn(apiClient, 'post').mockRejectedValue({ kind: 'timeout', status: 504, message: 'Gateway Timeout' })

    const user = userEvent.setup()
    renderDeal(newClient())

    await screen.findByLabelText('Your message')
    await user.type(screen.getByLabelText('Your message'), "Let's lock it in.")
    await user.click(screen.getByRole('button', { name: /finalize negotiation/i }))

    expect(await screen.findByText(/negotiation was saved/i)).toBeInTheDocument()
    expect(screen.queryByText(/504/)).not.toBeInTheDocument()
    expect(screen.getByLabelText('Your message')).toHaveValue("Let's lock it in.")
  })
})
