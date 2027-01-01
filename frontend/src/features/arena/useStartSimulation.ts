import { useMutation, useQueryClient } from '@tanstack/react-query'
import { apiClient } from '../../lib/apiClient'
import { queryKeys } from '../../lib/queryKeys'
import type { StartSimulationRequest, StartSimulationResponse } from '../../types/api'

// Primes the Arena's own query keys on a successful start so the first
// question renders immediately on arrival, with no extra fetch (see
// features/simulation/api.ts for the keys the Arena reads).
export function useStartSimulation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: StartSimulationRequest) =>
      apiClient.post<StartSimulationResponse>('/simulations', payload),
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
