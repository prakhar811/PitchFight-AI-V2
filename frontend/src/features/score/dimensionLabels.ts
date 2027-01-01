// Real rubric dimension keys (backend/app/scoring/engine.py's
// PITCH_DIMENSION_WEIGHTS / DEAL_DIMENSION_WEIGHTS) mapped to display
// labels. Never invent a dimension that isn't one of these.
export const PITCH_DIMENSION_LABEL: Record<string, string> = {
  clarity: 'Clarity',
  problem_understanding: 'Problem Understanding',
  market_awareness: 'Market Awareness',
  differentiation: 'Differentiation',
  business_model: 'Business Model',
  objection_handling: 'Objection Handling',
}

export const DEAL_DIMENSION_LABEL: Record<string, string> = {
  anchoring: 'Anchoring',
  evidence: 'Evidence',
  concession_control: 'Concession Control',
  alternatives: 'Alternatives',
  value_articulation: 'Value Articulation',
  closing: 'Closing',
}

export function scoreColor(score: number): string {
  if (score >= 75) return 'var(--pf-score-high)'
  if (score >= 50) return 'var(--pf-score-mid)'
  return 'var(--pf-score-low)'
}
