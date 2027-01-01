import { useQuery } from '@tanstack/react-query'
import { apiClient } from '../../lib/apiClient'
import { queryKeys } from '../../lib/queryKeys'
import type { JudgePersonaRead } from '../../types/api'

export function useJudgePersonas() {
  return useQuery({
    queryKey: queryKeys.judgePersonas,
    queryFn: () => apiClient.get<JudgePersonaRead[]>('/judge-personas', { auth: false }),
    staleTime: 10 * 60 * 1000, // catalog data, rarely changes
  })
}
