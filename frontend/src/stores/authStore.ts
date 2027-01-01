import { create } from 'zustand'
import { persist } from 'zustand/middleware'

interface AuthState {
  token: string | null
  setToken: (token: string) => void
  clear: () => void
}

// Only the JWT lives here — the user profile itself is server state,
// fetched via TanStack Query against GET /auth/me, not duplicated in
// Zustand. Persisted to localStorage so a refresh doesn't log the user out.
export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      token: null,
      setToken: (token) => set({ token }),
      clear: () => set({ token: null }),
    }),
    { name: 'pf-auth' },
  ),
)
