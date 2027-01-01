import { useQueryClient } from '@tanstack/react-query'
import { queryKeys } from '../../lib/queryKeys'
import type { ConversationEventRead, JudgeQuestionRead } from '../../types/api'

// The backend has no standalone "current question" endpoint — the only
// authoritative source on a hard refresh is the conversation history's
// last judge_question/judge_followup event. The cache primed by Ready
// Check / a just-submitted answer is used as a fast-path so the question
// appears instantly before the conversation fetch resolves; once real
// events load, they take over (see docs/Design/
// FRONTEND_V2_SCREEN_MAP.md's Arena data requirements).
export function deriveCurrentQuestion(events: ConversationEventRead[]): JudgeQuestionRead | null {
  for (let i = events.length - 1; i >= 0; i--) {
    const event = events[i]
    if (event.event_type === 'judge_question' || event.event_type === 'judge_followup') {
      return {
        question: event.content ?? '',
        attack_tag: typeof event.metadata.attack_tag === 'string' ? event.metadata.attack_tag : '',
        is_follow_up: Boolean(event.metadata.is_follow_up),
        expected_evidence: [],
      }
    }
  }
  return null
}

export function useCurrentQuestion(
  simulationId: string,
  events: ConversationEventRead[] | undefined,
): JudgeQuestionRead | null {
  const queryClient = useQueryClient()
  if (events && events.length > 0) {
    const derived = deriveCurrentQuestion(events)
    if (derived) return derived
  }
  return queryClient.getQueryData(queryKeys.simulations.currentQuestion(simulationId)) ?? null
}
