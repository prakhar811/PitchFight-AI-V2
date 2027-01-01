import { create } from 'zustand'

export interface Toast {
  id: string
  message: string
  variant: 'success' | 'error'
}

interface ToastState {
  toasts: Toast[]
  addToast: (message: string, variant?: Toast['variant']) => void
  removeToast: (id: string) => void
}

// Small, purpose-built store — not a full UI framework. Used only for
// successful retry, a recoverable-error acknowledgement, and rematch-style
// confirmations (see docs/Design/FRONTEND_V2_DESIGN_SYSTEM.md's feedback
// requirements).
export const useToastStore = create<ToastState>((set) => ({
  toasts: [],
  addToast: (message, variant = 'success') =>
    set((state) => ({
      toasts: [...state.toasts, { id: crypto.randomUUID(), message, variant }],
    })),
  removeToast: (id) => set((state) => ({ toasts: state.toasts.filter((t) => t.id !== id) })),
}))

export function useToast() {
  const addToast = useToastStore((state) => state.addToast)
  return addToast
}
