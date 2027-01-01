import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { apiClient } from '../../lib/apiClient'
import { HistoryPage } from './HistoryPage'
import type { SimulationHistoryResponse } from '../../types/api'

function newClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } })
}

function renderHistory(client: QueryClient) {
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <HistoryPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('HistoryPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('shows an empty state with no battles', async () => {
    vi.spyOn(apiClient, 'get').mockResolvedValue({ items: [], limit: 50, offset: 0 } as SimulationHistoryResponse)

    renderHistory(newClient())

    expect(await screen.findByText(/no battles on record/i)).toBeInTheDocument()
  })

  it('renders populated rows linking correctly by status', async () => {
    const response: SimulationHistoryResponse = {
      items: [
        {
          id: 'sim-active',
          pitch_id: 'p1',
          startup_name: 'ActiveCo',
          persona_type: 'skeptical_vc',
          difficulty: 'INVESTOR',
          status: 'ACTIVE',
          current_phase: 'DEAL',
          final_score: null,
          started_at: '2026-01-01T00:00:00Z',
          completed_at: null,
        },
        {
          id: 'sim-done',
          pitch_id: 'p2',
          startup_name: 'DoneCo',
          persona_type: 'technical_judge',
          difficulty: 'JUDGE',
          status: 'COMPLETED',
          current_phase: 'COMPLETED',
          final_score: '82.00',
          started_at: '2026-01-01T00:00:00Z',
          completed_at: '2026-01-01T01:00:00Z',
        },
      ],
      limit: 50,
      offset: 0,
    }
    vi.spyOn(apiClient, 'get').mockResolvedValue(response)

    renderHistory(newClient())

    const activeLink = (await screen.findByText('ActiveCo')).closest('a')
    const doneLink = screen.getByText('DoneCo').closest('a')

    expect(activeLink).toHaveAttribute('href', '/arena/sim-active/deal')
    expect(doneLink).toHaveAttribute('href', '/history/sim-done')
    // "82" renders both as the row's final score and in the personal-best
    // summary derived from the same fetched page.
    expect(screen.getAllByText('82').length).toBeGreaterThan(0)
  })
})
