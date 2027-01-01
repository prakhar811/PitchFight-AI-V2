import { beforeEach, describe, expect, it } from 'vitest'
import {
  earliestIncompleteStep,
  isJudgeStepComplete,
  isPitchStepComplete,
  useSetupWizardStore,
} from './setupWizardStore'

describe('setupWizardStore', () => {
  beforeEach(() => {
    localStorage.clear()
    useSetupWizardStore.getState().resetSetupWizard()
  })

  it('starts empty', () => {
    const state = useSetupWizardStore.getState()
    expect(state.pitchId).toBeNull()
    expect(state.personaType).toBeNull()
    expect(state.difficulty).toBeNull()
  })

  it('resetSetupWizard clears everything', () => {
    const store = useSetupWizardStore.getState()
    store.setPitchId('p1')
    store.setPersonaType('skeptical_vc')
    store.setDifficulty('INVESTOR')

    useSetupWizardStore.getState().resetSetupWizard()

    const state = useSetupWizardStore.getState()
    expect(state.pitchId).toBeNull()
    expect(state.personaType).toBeNull()
    expect(state.difficulty).toBeNull()
  })

  describe('earliestIncompleteStep', () => {
    it('is "pitch" when nothing is set', () => {
      expect(earliestIncompleteStep({ pitchId: null, personaType: null, difficulty: null })).toBe(
        'pitch',
      )
    })

    it('is "judge" once pitch exists but judge/difficulty do not', () => {
      expect(
        earliestIncompleteStep({ pitchId: 'p1', personaType: null, difficulty: null }),
      ).toBe('judge')
    })

    it('is null once pitch, persona, and difficulty are all set', () => {
      expect(
        earliestIncompleteStep({ pitchId: 'p1', personaType: 'skeptical_vc', difficulty: 'INVESTOR' }),
      ).toBeNull()
    })
  })

  it('isPitchStepComplete/isJudgeStepComplete reflect partial completion', () => {
    expect(isPitchStepComplete({ pitchId: null })).toBe(false)
    expect(isPitchStepComplete({ pitchId: 'p1' })).toBe(true)
    expect(isJudgeStepComplete({ personaType: 'skeptical_vc', difficulty: null })).toBe(false)
    expect(isJudgeStepComplete({ personaType: 'skeptical_vc', difficulty: 'JUDGE' })).toBe(true)
  })
})
