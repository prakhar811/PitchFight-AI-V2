import { describe, expect, it } from 'vitest'
import { arenaPathForPhase, simulationRowHref } from './simulationRouting'
import type { SimulationHistoryItem, SimulationPhase } from '../../types/api'

describe('arenaPathForPhase', () => {
  const id = 'sim-1'

  it.each([
    ['PITCH_BATTLE', `/arena/${id}`],
    ['PITCH_SCORING', `/arena/${id}/score`],
    ['RETRY', `/arena/${id}/score`],
    ['DEAL', `/arena/${id}/deal`],
    ['DEAL_SCORING', `/arena/${id}/deal`],
    ['COMPLETED', `/arena/${id}/report`],
  ] as [SimulationPhase, string][])('%s -> %s', (phase, expected) => {
    expect(arenaPathForPhase(id, phase)).toBe(expected)
  })
})

describe('simulationRowHref', () => {
  const base: SimulationHistoryItem = {
    id: 'sim-1',
    pitch_id: 'pitch-1',
    startup_name: 'StudyPlanner AI',
    persona_type: 'skeptical_vc',
    difficulty: 'INVESTOR',
    status: 'COMPLETED',
    current_phase: 'COMPLETED',
    final_score: '80.00',
    started_at: '',
    completed_at: '',
  }

  it('routes an ACTIVE simulation back into the live arena at its real phase', () => {
    expect(simulationRowHref({ ...base, status: 'ACTIVE', current_phase: 'DEAL' })).toBe(
      '/arena/sim-1/deal',
    )
  })

  it('routes a COMPLETED/ABANDONED/FAILED simulation to its replay', () => {
    expect(simulationRowHref({ ...base, status: 'COMPLETED' })).toBe('/history/sim-1')
    expect(simulationRowHref({ ...base, status: 'ABANDONED' })).toBe('/history/sim-1')
    expect(simulationRowHref({ ...base, status: 'FAILED' })).toBe('/history/sim-1')
  })
})
