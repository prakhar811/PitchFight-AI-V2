import { describe, expect, it } from 'vitest'
import { bestFinalScore } from './bestFinalScore'
import type { SimulationHistoryItem } from '../../types/api'

const battles = (...scores: (string | null)[]) =>
  scores.map((final_score) => ({ final_score }) as SimulationHistoryItem)

describe('bestFinalScore', () => {
  it('compares the API decimal strings as numbers, not as text', () => {
    expect(bestFinalScore(battles('9.50', '85.00'))).toBe(85)
    expect(bestFinalScore(battles('95.00', '100.00', null))).toBe(100)
  })

  it('is null when no battle has a final score', () => {
    expect(bestFinalScore(battles(null))).toBeNull()
    expect(bestFinalScore([])).toBeNull()
  })
})
