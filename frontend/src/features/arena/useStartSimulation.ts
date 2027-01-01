import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { apiClient, newIdempotencyKey } from '../../lib/apiClient'
import { queryKeys } from '../../lib/queryKeys'
import type { StartSimulationRequest, StartSimulationResponse } from '../../types/api'

// Primes the Arena's own query keys on a successful start so the first
// question renders immediately on arrival, with no extra fetch (see
// features/simulation/api.ts for the keys the Arena reads).
export function useStartSimulation() {
  const queryClient = useQueryClient()
  // One battle per visit to the page: trying again after a timeout returns the
  // battle that may have started, and coming back later starts a new one.
  const [idempotencyKey] = useState(newIdempotencyKey)
  return useMutation({
    mutationFn: (payload: StartSimulationRequest) =>
      apiClient.post<StartSimulationResponse>('/simulations', payload, { idempotencyKey }),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.simulations.state(data.simulation.id), data.simulation)
      queryClient.setQueryData(
        queryKeys.simulations.currentQuestion(data.simulation.id),
        data.judge_question,
      )
      queryClient.invalidateQueries({ queryKey: queryKeys.simulations.historyAll })
    },
  })
}
