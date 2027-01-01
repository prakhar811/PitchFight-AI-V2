// Mirrors real backend schemas (backend/app/schemas/*.py). Never invent
// fields that don't exist on the real response models.

// The backend's limits (backend/app/schemas/common.py). Longer text is refused.
export const MAX_MESSAGE_CHARS = 4000
export const MAX_NAME_CHARS = 255

// Python Decimals arrive as JSON strings, e.g. "82.50". Convert with Number()
// before comparing or rounding: as text, "9.50" > "85.00".
export type DecimalString = string

export interface UserRead {
  id: string
  email: string
  created_at: string
  updated_at: string
}

export interface TokenResponse {
  access_token: string
  token_type: string
  expires_in: number
}

export interface PitchRead {
  id: string
  user_id: string
  startup_name: string
  problem: string
  target_users: string
  solution: string
  why_ai: string | null
  traction: string | null
  competitors: string | null
  ask: string | null
  created_at: string
  updated_at: string
}

export interface PitchCreate {
  startup_name: string
  problem: string
  target_users: string
  solution: string
  why_ai?: string | null
  traction?: string | null
  competitors?: string | null
  ask?: string | null
}

export type PitchUpdate = Partial<PitchCreate>

export interface JudgePersonaRead {
  id: string
  persona_type: string
  name: string
  description: string
  config_key: string
  active: boolean
  created_at: string
  updated_at: string
}

export type Difficulty = 'PRACTICE' | 'JUDGE' | 'INVESTOR'
export type SimulationStatus = 'ACTIVE' | 'COMPLETED' | 'ABANDONED' | 'FAILED'
export type SimulationPhase =
  | 'PITCH_BATTLE'
  | 'PITCH_SCORING'
  | 'RETRY'
  | 'DEAL'
  | 'DEAL_SCORING'
  | 'COMPLETED'
export type DealStatus = 'NOT_AVAILABLE' | 'AVAILABLE' | 'SKIPPED' | 'COMPLETED'

export interface SimulationRead {
  id: string
  user_id: string
  pitch_id: string | null
  judge_persona_id: string
  pitch_snapshot: Record<string, unknown>
  judge_config_version: string
  difficulty: Difficulty
  status: SimulationStatus
  current_phase: SimulationPhase
  battle_round_count: number
  deal_round_count: number
  deal_status: DealStatus
  deal_type: string | null
  started_at: string
  completed_at: string | null
  failure_reason: string | null
  created_at: string
  updated_at: string
}

export interface CriterionResult {
  score: number
  weight: number
  reason: string
  evidence: string[]
  // Only on scorecards graded from cited evidence.
  level?: number | null
  refs?: Record<string, string[]> | null
  missing?: string[] | null
}

// What the application itself worked out. It holds more than is listed here.
export type ScorecardCoaching = Record<string, unknown> & {
  deal_eligibility?: { eligible: boolean; needed: string[] }
}

export interface ScorecardRead {
  id: string
  simulation_session_id: string
  scorecard_type: 'PITCH' | 'DEAL' | 'FINAL'
  overall_score: DecimalString
  overall_label: string | null
  rubric_version: string
  basis: 'PITCH_ONLY' | 'PITCH_AND_DEAL' | null
  dimensions: Record<string, CriterionResult>
  strengths: unknown[]
  weaknesses: unknown[]
  feedback: string | null
  coaching: ScorecardCoaching | null
  created_at: string
  updated_at: string
}

// GET /api/v1/simulations — one row per past/active simulation.
export interface SimulationHistoryItem {
  id: string
  pitch_id: string | null
  startup_name: string | null
  persona_type: string
  difficulty: Difficulty
  status: SimulationStatus
  current_phase: SimulationPhase
  final_score: DecimalString | null
  started_at: string
  completed_at: string | null
}

export interface SimulationHistoryResponse {
  items: SimulationHistoryItem[]
  limit: number
  offset: number
}

// ---------------------------------------------------------------------------
// Simulation workflow — start/answer flow (backend/app/schemas/simulation.py)
// ---------------------------------------------------------------------------

export interface StartSimulationRequest {
  pitch_id: string
  persona_type: string
  difficulty: Difficulty
}

export interface JudgeQuestionRead {
  question: string
  attack_tag: string
  is_follow_up: boolean
  expected_evidence: string[]
}

// The immutable snapshot of the 8 pitch fields taken when the simulation
// started — never re-fetched from the live (possibly since-edited) Pitch
// row. Same shape as PitchCreate.
export type PitchSnapshot = PitchCreate

export interface SimulationStateRead {
  id: string
  status: SimulationStatus
  current_phase: SimulationPhase
  difficulty: Difficulty
  judge_config_version: string
  battle_round_count: number
  deal_round_count: number
  deal_status: DealStatus
  active_attack_tag: string | null
  attack_attempts: Record<string, number>
  completed_attack_tags: string[]
  last_answer_quality: string | null
  started_at: string
  completed_at: string | null
  pitch_id: string | null
  persona_type: string | null
  pitch_snapshot: PitchSnapshot
}

export interface StartSimulationResponse {
  simulation: SimulationStateRead
  judge_question: JudgeQuestionRead
}

// ---------------------------------------------------------------------------
// Battle answer, retry, deal, complete, conversation, scorecards
// ---------------------------------------------------------------------------

export interface AnswerActionRequest {
  answer: string
  // The round being answered (battle_round_count), so that a late or repeated
  // request can't answer the next question.
  round?: number
}

export interface AnswerActionResponse {
  simulation: SimulationStateRead
  judge_question: JudgeQuestionRead | null
  pitch_scorecard: ScorecardRead | null
}

export interface RetryActionRequest {
  original_answer: string
  retry_answer: string
}

export interface RetryFeedbackRead {
  feedback: string
  improved: boolean
  remaining_gap: string | null
}

export interface RetryActionResponse {
  simulation: SimulationStateRead
  feedback: RetryFeedbackRead
}

export interface DealActionRequest {
  message: string
  finalize: boolean
  // The round this message opens: deal_round_count + 1.
  round?: number
}

export type DealDecision = 'ACCEPT' | 'REJECT' | 'COUNTER' | 'DISCUSS'

export interface DealTerms {
  amount: DecimalString
  equity_percent: DecimalString
}

export interface DealResponseRead {
  response: string
  decision: DealDecision
  // Set for ACCEPT and COUNTER only.
  terms: DealTerms | null
  negotiation_tag: string | null
}

export interface DealActionResponse {
  simulation: SimulationStateRead
  judge_response: DealResponseRead | null
  deal_scorecard: ScorecardRead | null
  final_scorecard: ScorecardRead | null
}

export interface CompleteActionResponse {
  simulation: SimulationStateRead
  final_scorecard: ScorecardRead
  already_completed: boolean
}

export interface ConversationEventRead {
  sequence: number
  phase: string | null
  event_type: string
  role: string | null
  content: string | null
  round: number | null
  input_mode: string | null
  metadata: Record<string, unknown>
  created_at: string | null
}

export interface ConversationReplayResponse {
  simulation_id: string
  events: ConversationEventRead[]
  // Send as `after` for the next page. null on the last page.
  next_after: number | null
}

export interface ScorecardListResponse {
  pitch: ScorecardRead | null
  deal: ScorecardRead | null
  final: ScorecardRead | null
}
