import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { DashboardPage } from './DashboardPage'
import * as authHooks from '../auth/useAuth'
import * as historyHooks from '../simulation/api'

function renderDashboard() {
  return render(
    <MemoryRouter>
      <DashboardPage />
    </MemoryRouter>,
  )
}

describe('DashboardPage', () => {
  it('shows an empty state when there are no simulations', () => {
    vi.spyOn(authHooks, 'useCurrentUser').mockReturnValue({
      data: { id: '1', email: 'founder@example.com', created_at: '', updated_at: '' },
    } as ReturnType<typeof authHooks.useCurrentUser>)
    vi.spyOn(historyHooks, 'useSimulationHistory').mockReturnValue({
      data: { items: [], limit: 20, offset: 0 },
      isLoading: false,
      isError: false,
    } as unknown as ReturnType<typeof historyHooks.useSimulationHistory>)

    renderDashboard()

    expect(screen.getByText(/haven't entered the arena yet/i)).toBeInTheDocument()
  })

  it('renders simulation rows when data is loaded', () => {
    vi.spyOn(authHooks, 'useCurrentUser').mockReturnValue({
      data: { id: '1', email: 'founder@example.com', created_at: '', updated_at: '' },
    } as ReturnType<typeof authHooks.useCurrentUser>)
    vi.spyOn(historyHooks, 'useSimulationHistory').mockReturnValue({
      data: {
        items: [
          {
            id: 'sim-1',
            pitch_id: 'pitch-1',
            startup_name: 'StudyPlanner AI',
            persona_type: 'skeptical_vc',
            difficulty: 'INVESTOR',
            status: 'COMPLETED',
            current_phase: 'COMPLETED',
            final_score: '82.00',
            started_at: '2026-01-01T00:00:00Z',
            completed_at: '2026-01-01T01:00:00Z',
          },
        ],
        limit: 20,
        offset: 0,
      },
      isLoading: false,
      isError: false,
    } as unknown as ReturnType<typeof historyHooks.useSimulationHistory>)

    renderDashboard()

    expect(screen.getByText('StudyPlanner AI')).toBeInTheDocument()
    // "82" renders both as the row's final score and as the derived
    // personal-best stat tile.
    expect(screen.getAllByText('82').length).toBeGreaterThan(0)
  })
})
