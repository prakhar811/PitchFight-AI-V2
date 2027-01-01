import type { SimulationHistoryItem } from '../../types/api'

// Highest final score among the fetched battles, or null if none has one yet.
export function bestFinalScore(items: SimulationHistoryItem[]): number | null {
  const scores = items.flatMap((item) => (item.final_score === null ? [] : [Number(item.final_score)]))
  return scores.length > 0 ? Math.max(...scores) : null
}
