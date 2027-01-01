import { act, renderHook } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { apiClient } from '../../lib/apiClient'
import { TestProviders } from '../../test/TestProviders'
import type { StartSimulationRequest } from '../../types/api'
import { useStartSimulation } from './useStartSimulation'

const PAYLOAD = { pitch_id: 'p', persona_type: 'skeptical_vc', difficulty: 'JUDGE' }

afterEach(() => vi.restoreAllMocks())

it('tries again with the same key, and uses a new one on the next visit', async () => {
  const post = vi.spyOn(apiClient, 'post').mockRejectedValue(new Error('timeout'))
  const start = async (hook: { current: ReturnType<typeof useStartSimulation> }) =>
    act(async () => {
      await hook.current.mutateAsync(PAYLOAD as StartSimulationRequest).catch(() => undefined)
    })

  const first = renderHook(() => useStartSimulation(), { wrapper: TestProviders })
  await start(first.result)
  await start(first.result)
  const second = renderHook(() => useStartSimulation(), { wrapper: TestProviders })
  await start(second.result)

  const keys = post.mock.calls.map((call) => call[2]?.idempotencyKey)
  expect(keys[0]).toMatch(/^[0-9a-f]{32}$/)
  expect(keys[1]).toBe(keys[0])
  expect(keys[2]).not.toBe(keys[0])
})
