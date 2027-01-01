import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiClient } from '../../lib/apiClient'
import { queryKeys } from '../../lib/queryKeys'
import { useAuthStore } from '../../stores/authStore'
import type { TokenResponse, UserRead } from '../../types/api'

export function useCurrentUser() {
  const token = useAuthStore((state) => state.token)
  return useQuery({
    queryKey: queryKeys.me,
    queryFn: () => apiClient.get<UserRead>('/auth/me'),
    enabled: Boolean(token),
    retry: false,
  })
}

export function useLogin() {
  const setToken = useAuthStore((state) => state.setToken)
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: { email: string; password: string }) =>
      apiClient.post<TokenResponse>('/auth/login', payload, { auth: false }),
    onSuccess: (data) => {
      setToken(data.access_token)
      queryClient.invalidateQueries({ queryKey: queryKeys.me })
    },
  })
}

export function useRegister() {
  return useMutation({
    mutationFn: (payload: { email: string; password: string }) =>
      apiClient.post<UserRead>('/auth/register', payload, { auth: false }),
  })
}

export function useLogout() {
  const clear = useAuthStore((state) => state.clear)
  const queryClient = useQueryClient()
  return () => {
    clear()
    queryClient.clear()
  }
}
