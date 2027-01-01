// Human-readable labels for the real event_type values MongoConversation
// events are recorded with (see simulation_workflow_service.py's
// record_event calls). Shared between Battle Log (live) and Replay (past).
export const EVENT_TYPE_LABEL: Record<string, string> = {
  founder_answer: "Founder's Answer",
  judge_question: "Judge's Question",
  judge_followup: 'Follow-up Question',
  founder_retry_answer: 'Retry Attempt',
  judge_retry_feedback: 'Coach Feedback',
  founder_deal_message: "Founder's Offer",
  judge_deal_response: "Judge's Response",
}

export function eventTypeLabel(eventType: string): string {
  return EVENT_TYPE_LABEL[eventType] ?? eventType.replace(/_/g, ' ')
}

export const PHASE_LABEL: Record<string, string> = {
  PITCH_BATTLE: 'Pitch Battle',
  PITCH_SCORING: 'Scoring',
  RETRY: 'Retry Coaching',
  DEAL: 'Deal Negotiation',
  DEAL_SCORING: 'Finalizing',
  COMPLETED: 'Completed',
}

export function phaseLabel(phase: string | null): string {
  if (!phase) return 'Unknown phase'
  return PHASE_LABEL[phase] ?? phase
}

export function formatEventTime(createdAt: string | null): string {
  if (!createdAt) return ''
  return new Date(createdAt).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
}

export function formatDate(dateString: string | null): string {
  if (!dateString) return ''
  return new Date(dateString).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}
