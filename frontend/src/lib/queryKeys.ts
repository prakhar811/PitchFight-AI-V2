// Single source of truth for every TanStack Query key in the app. Never
// spell a query key inline elsewhere — import from here so invalidations
// stay precise (no accidental giant global invalidations) and cache reads
// (e.g. the Ready Check -> Arena hand-off) always target the same key.
export const queryKeys = {
  me: ['auth', 'me'] as const,
  judgePersonas: ['judge-personas'] as const,
  pitch: (pitchId: string) => ['pitch', pitchId] as const,
  simulations: {
    // Prefix-only key for invalidation — matches every history query
    // regardless of limit/offset (TanStack's default partial matching).
    historyAll: ['simulations', 'history'] as const,
    history: (params?: { limit?: number; offset?: number }) =>
      ['simulations', 'history', params ?? {}] as const,
    state: (simulationId: string) => ['simulations', simulationId, 'state'] as const,
    currentQuestion: (simulationId: string) =>
      ['simulations', simulationId, 'currentQuestion'] as const,
    conversation: (simulationId: string) => ['simulations', simulationId, 'conversation'] as const,
    scorecards: (simulationId: string) => ['simulations', simulationId, 'scorecards'] as const,
  },
}
