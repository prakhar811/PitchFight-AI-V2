import { useMutation, useQuery } from '@tanstack/react-query'
import { apiClient } from '../../lib/apiClient'
import { queryKeys } from '../../lib/queryKeys'
import type { PitchCreate, PitchRead, PitchUpdate } from '../../types/api'

export function useCreatePitch() {
  return useMutation({
    mutationFn: (payload: PitchCreate) => apiClient.post<PitchRead>('/pitches', payload),
  })
}

export function useUpdatePitch() {
  return useMutation({
    mutationFn: ({ pitchId, payload }: { pitchId: string; payload: PitchUpdate }) =>
      apiClient.patch<PitchRead>(`/pitches/${pitchId}`, payload),
  })
}

// Defensive fallback only — normal flow reads the pitch draft straight out
// of the persisted setup-wizard store, no extra round trip needed.
export function useGetPitch(pitchId: string | null) {
  return useQuery({
    queryKey: queryKeys.pitch(pitchId ?? ''),
    queryFn: () => apiClient.get<PitchRead>(`/pitches/${pitchId}`),
    enabled: Boolean(pitchId),
  })
}
