import { beforeEach, describe, expect, it } from 'vitest'
import { useAuthStore } from './authStore'

describe('authStore', () => {
  beforeEach(() => {
    useAuthStore.getState().clear()
  })

  it('starts with no token', () => {
    expect(useAuthStore.getState().token).toBeNull()
  })

  it('setToken stores the token', () => {
    useAuthStore.getState().setToken('abc123')
    expect(useAuthStore.getState().token).toBe('abc123')
  })

  it('clear removes the token', () => {
    useAuthStore.getState().setToken('abc123')
    useAuthStore.getState().clear()
    expect(useAuthStore.getState().token).toBeNull()
  })
})
