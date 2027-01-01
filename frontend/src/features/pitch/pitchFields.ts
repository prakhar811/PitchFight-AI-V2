import { MAX_MESSAGE_CHARS, MAX_NAME_CHARS, type PitchCreate } from '../../types/api'

export interface FieldMeta {
  key: keyof PitchCreate
  label: string
  required: boolean
  placeholder: string
  softLimit: number
  /** Long-form fields render as textareas and span the full form width. */
  multiline?: boolean
}

// Order matters: the two short required fields pair up on one row, then
// the long-form ones span the full width, then the optional pairs — which
// keeps the two-column desktop grid balanced (reference 07).
// Soft limits are guidance only, so counters never block submission. The
// backend's real limits are much higher (see maxFieldChars).
export const PITCH_FIELDS: FieldMeta[] = [
  { key: 'startup_name', label: 'Startup name', required: true, placeholder: 'StudyPlanner AI', softLimit: 60 },
  {
    key: 'target_users',
    label: 'Target users',
    required: true,
    placeholder: 'Who feels this problem most?',
    softLimit: 120,
  },
  {
    key: 'problem',
    label: 'Problem',
    required: true,
    placeholder: 'What painful problem are you solving?',
    softLimit: 280,
    multiline: true,
  },
  {
    key: 'solution',
    label: 'Solution',
    required: true,
    placeholder: 'How does your product solve it?',
    softLimit: 280,
    multiline: true,
  },
  {
    key: 'why_ai',
    label: 'Why AI (optional)',
    required: false,
    placeholder: 'Why does this need AI, specifically?',
    softLimit: 200,
    multiline: true,
  },
  {
    key: 'traction',
    label: 'Traction (optional)',
    required: false,
    placeholder: 'Signups, revenue, pilots — whatever you have',
    softLimit: 160,
    multiline: true,
  },
  {
    key: 'competitors',
    label: 'Competitors (optional)',
    required: false,
    placeholder: 'Who else is solving this?',
    softLimit: 160,
  },
  {
    key: 'ask',
    label: 'The ask (optional)',
    required: false,
    placeholder: 'What are you asking for?',
    softLimit: 120,
  },
]

export const REQUIRED_PITCH_FIELDS = PITCH_FIELDS.filter((field) => field.required).map(
  (f) => f.key,
)

export function maxFieldChars(key: keyof PitchCreate): number {
  return key === 'startup_name' ? MAX_NAME_CHARS : MAX_MESSAGE_CHARS
}
