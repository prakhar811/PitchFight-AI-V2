// Maps the 3 canonical persona_type values to their processed WebP assets
// under public/assets/judges/. Do not add personas here — only these three
// exist in the backend catalog (see GET /judge-personas).

export const JUDGE_PERSONAS = ['skeptical_vc', 'technical_judge', 'hackathon_judge'] as const
export type JudgePersonaType = (typeof JUDGE_PERSONAS)[number]

const SLUG_BY_PERSONA: Record<JudgePersonaType, string> = {
  skeptical_vc: 'skeptical-vc',
  technical_judge: 'technical-judge',
  hackathon_judge: 'hackathon-judge',
}

export const JUDGE_DISPLAY_NAME: Record<JudgePersonaType, string> = {
  skeptical_vc: 'The Skeptical VC',
  technical_judge: 'The Technical Judge',
  hackathon_judge: 'The Hackathon Judge',
}

type Pose = 'avatar' | 'standing' | 'desk' | 'verdict'

export function judgeAssetUrl(personaType: string, pose: Pose): string {
  const slug = SLUG_BY_PERSONA[personaType as JudgePersonaType] ?? personaType
  return `/assets/judges/${slug}/${pose}.webp`
}

export const DIFFICULTY_LABEL: Record<'PRACTICE' | 'JUDGE' | 'INVESTOR', string> = {
  PRACTICE: 'Warm-Up',
  JUDGE: 'Challenger',
  INVESTOR: 'Boardroom',
}

export const DIFFICULTY_DESCRIPTION: Record<'PRACTICE' | 'JUDGE' | 'INVESTOR', string> = {
  PRACTICE: 'Friendly pressure to warm up your pitch and find rough edges.',
  JUDGE: 'Realistic pushback from a focused, skeptical evaluator.',
  INVESTOR: 'Full investor-grade scrutiny — bring your strongest evidence.',
}

// Presentational only — short tags summarizing each persona's real
// `description` field from the backend catalog. Not returned by the API,
// so kept here rather than fabricated as if server-driven.
export const JUDGE_FOCUS_TAGS: Record<JudgePersonaType, string[]> = {
  skeptical_vc: ['Market Size', 'Moat', 'Revenue Logic'],
  technical_judge: ['Architecture', 'Scalability', 'Data Quality'],
  hackathon_judge: ['Novelty', 'Demo Clarity', 'MVP Strength'],
}
