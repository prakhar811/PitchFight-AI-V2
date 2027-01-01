// Centralized typed hooks for every simulation-workflow endpoint. Pages
// never call apiClient directly — they go through one of these, so cache
// invalidation stays precise and the request/response shapes are checked
// once, here, against the real backend contract (backend/app/schemas/
// simulation.py), not re-guessed in every component.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiClient } from '../../lib/apiClient'
import { queryKeys } from '../../lib/queryKeys'
import type {
  AnswerActionRequest,
  AnswerActionResponse,
  CompleteActionResponse,
  ConversationReplayResponse,
  DealActionRequest,
  DealActionResponse,
  RetryActionRequest,
  RetryActionResponse,
  ScorecardListResponse,
  SimulationHistoryResponse,
  SimulationStateRead,
} from '../../types/api'

export function useSimulation(simulationId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.simulations.state(simulationId ?? ''),
    queryFn: () => apiClient.get<SimulationStateRead>(`/simulations/${simulationId}`),
    enabled: Boolean(simulationId),
  })
}

export function useConversation(simulationId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.simulations.conversation(simulationId ?? ''),
    queryFn: () =>
      apiClient.get<ConversationReplayResponse>(`/simulations/${simulationId}/conversation`),
    enabled: Boolean(simulationId),
  })
}

export function useScorecards(simulationId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.simulations.scorecards(simulationId ?? ''),
    queryFn: () => apiClient.get<ScorecardListResponse>(`/simulations/${simulationId}/scorecards`),
    enabled: Boolean(simulationId),
  })
}

export function useSimulationHistory(params?: { limit?: number; offset?: number }) {
  const query = new URLSearchParams()
  if (params?.limit) query.set('limit', String(params.limit))
  if (params?.offset) query.set('offset', String(params.offset))
  const suffix = query.toString() ? `?${query.toString()}` : ''

  return useQuery({
    queryKey: queryKeys.simulations.history(params),
    queryFn: () => apiClient.get<SimulationHistoryResponse>(`/simulations${suffix}`),
  })
}

// A successful mutation updates this simulation's own cached state/
// conversation/scorecards precisely — never a blanket invalidation of
// unrelated simulations.
function useSimulationCacheUpdater(simulationId: string) {
  const queryClient = useQueryClient()
  return (state: SimulationStateRead) => {
    queryClient.setQueryData(queryKeys.simulations.state(simulationId), state)
    queryClient.invalidateQueries({ queryKey: queryKeys.simulations.conversation(simulationId) })
  }
}

export function useSubmitAnswer(simulationId: string) {
  const updateCache = useSimulationCacheUpdater(simulationId)
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: AnswerActionRequest) =>
      apiClient.post<AnswerActionResponse>(`/simulations/${simulationId}/answer`, payload),
    onSuccess: (data) => {
      updateCache(data.simulation)
      if (data.pitch_scorecard) {
        queryClient.invalidateQueries({ queryKey: queryKeys.simulations.scorecards(simulationId) })
      }
      if (data.judge_question) {
        queryClient.setQueryData(queryKeys.simulations.currentQuestion(simulationId), data.judge_question)
      }
    },
  })
}

export function useSubmitRetry(simulationId: string) {
  const updateCache = useSimulationCacheUpdater(simulationId)
  return useMutation({
    mutationFn: (payload: RetryActionRequest) =>
      apiClient.post<RetryActionResponse>(`/simulations/${simulationId}/retry`, payload),
    onSuccess: (data) => updateCache(data.simulation),
  })
}

export function useSubmitDeal(simulationId: string) {
  const updateCache = useSimulationCacheUpdater(simulationId)
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: DealActionRequest) =>
      apiClient.post<DealActionResponse>(`/simulations/${simulationId}/deal`, payload),
    onSuccess: (data) => {
      updateCache(data.simulation)
      if (data.deal_scorecard || data.final_scorecard) {
        queryClient.invalidateQueries({ queryKey: queryKeys.simulations.scorecards(simulationId) })
      }
    },
  })
}

export function useCompleteSimulation(simulationId: string) {
  const updateCache = useSimulationCacheUpdater(simulationId)
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiClient.post<CompleteActionResponse>(`/simulations/${simulationId}/complete`, {}),
    onSuccess: (data) => {
      updateCache(data.simulation)
      queryClient.invalidateQueries({ queryKey: queryKeys.simulations.scorecards(simulationId) })
      queryClient.invalidateQueries({ queryKey: queryKeys.simulations.historyAll })
    },
  })
}
