import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { Difficulty, PitchCreate } from '../types/api'

// In-progress Pitch Setup -> Judge Selection -> Ready Check wizard state.
// Nothing here is durable until POST /simulations is actually called —
// this is pure client-side scratch state for the 3-step setup flow (see
// docs/Design/FRONTEND_V2_DESIGN_SYSTEM.md section 18, "Setup stepper").
// Persisted to localStorage (like authStore) so a refresh or back/forward
// navigation mid-wizard doesn't lose the founder's work.
interface SetupWizardState {
  pitchId: string | null
  pitchDraft: PitchCreate | null
  personaType: string | null
  difficulty: Difficulty | null
  setPitchId: (pitchId: string) => void
  setPitchDraft: (draft: PitchCreate) => void
  setPersonaType: (personaType: string) => void
  setDifficulty: (difficulty: Difficulty) => void
  resetSetupWizard: () => void
  /** Final Report's "Rematch": reuse the same pitch, but force a fresh
   * judge/difficulty choice rather than carrying over the last matchup. */
  startRematch: (pitchId: string, pitchDraft: PitchCreate) => void
}

const INITIAL_STATE = {
  pitchId: null,
  pitchDraft: null,
  personaType: null,
  difficulty: null,
} as const

export const useSetupWizardStore = create<SetupWizardState>()(
  persist(
    (set) => ({
      ...INITIAL_STATE,
      setPitchId: (pitchId) => set({ pitchId }),
      setPitchDraft: (pitchDraft) => set({ pitchDraft }),
      setPersonaType: (personaType) => set({ personaType }),
      setDifficulty: (difficulty) => set({ difficulty }),
      resetSetupWizard: () => set(INITIAL_STATE),
      startRematch: (pitchId, pitchDraft) =>
        set({ pitchId, pitchDraft, personaType: null, difficulty: null }),
    }),
    { name: 'pf-setup-wizard' },
  ),
)

export type SetupStep = 'pitch' | 'judge' | 'ready'

export function isPitchStepComplete(state: Pick<SetupWizardState, 'pitchId'>): boolean {
  return Boolean(state.pitchId)
}

export function isJudgeStepComplete(
  state: Pick<SetupWizardState, 'personaType' | 'difficulty'>,
): boolean {
  return Boolean(state.personaType && state.difficulty)
}

// Earliest step the wizard is missing data for, or null if fully complete —
// used to guard direct URL entry into a later step (see router guards).
export function earliestIncompleteStep(
  state: Pick<SetupWizardState, 'pitchId' | 'personaType' | 'difficulty'>,
): SetupStep | null {
  if (!isPitchStepComplete(state)) return 'pitch'
  if (!isJudgeStepComplete(state)) return 'judge'
  return null
}

export const SETUP_STEP_PATH: Record<SetupStep, string> = {
  pitch: '/arena/new/pitch',
  judge: '/arena/new/judge',
  ready: '/arena/new/ready',
}
