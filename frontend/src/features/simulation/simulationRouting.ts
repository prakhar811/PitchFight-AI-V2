import { useSimulation } from './api'
import type { SimulationHistoryItem, SimulationPhase, SimulationStateRead } from '../../types/api'

// Single source of truth for "which /arena/* screen does this backend
// phase belong to" — every route guard and every cross-link (Dashboard,
// History, Final Report's "Rematch") goes through this, never a
// hand-rolled switch statement of its own (see docs/Design/
// FRONTEND_V2_DESIGN_SYSTEM.md's Battle Phase Navigation requirement).
//
// PITCH_SCORING and DEAL_SCORING are near-instantaneous phases the backend
// normally never leaves a session sitting in (see
// docs/architecture/PHASE_16_RELIABILITY.md) — they only appear here as a
// defensive fallback if a crash stranded a session mid-transition, so both
// route to the screen that would show once scoring actually finishes.
export function arenaPathForPhase(simulationId: string, phase: SimulationPhase): string {
  switch (phase) {
    case 'PITCH_BATTLE':
      return `/arena/${simulationId}`
    case 'PITCH_SCORING':
    case 'RETRY':
      return `/arena/${simulationId}/score`
    case 'DEAL':
    case 'DEAL_SCORING':
      return `/arena/${simulationId}/deal`
    case 'COMPLETED':
      return `/arena/${simulationId}/report`
  }
}

// Phases each guarded route is actually valid for. A phase not in the set
// means "this isn't the current step anymore" — the guard redirects to
// arenaPathForPhase's answer instead of rendering stale/wrong content.
// Shared by the Dashboard's "recent simulations" and the full History
// screen so both link to the same place for the same reason: an ACTIVE
// simulation resumes wherever the backend's real phase says it is; a
// COMPLETED/ABANDONED/FAILED one goes to its own read-only replay.
export function simulationRowHref(item: SimulationHistoryItem): string {
  if (item.status === 'ACTIVE') return arenaPathForPhase(item.id, item.current_phase)
  return `/history/${item.id}`
}

export type ArenaScreen = 'battle' | 'score' | 'retry' | 'deal' | 'report'

export const ALLOWED_PHASES: Record<ArenaScreen, SimulationPhase[]> = {
  battle: ['PITCH_BATTLE'],
  score: ['RETRY', 'PITCH_SCORING'],
  retry: ['RETRY'],
  // RETRY is included because Deal Room is reachable from the Scorecard's
  // "Enter negotiation" CTA *before* the first /deal call has transitioned
  // the backend to DEAL — the page itself checks deal_status === AVAILABLE
  // to reject a RETRY visit where the deal was never offered.
  deal: ['RETRY', 'DEAL', 'DEAL_SCORING'],
  report: ['COMPLETED'],
}

interface SimulationGuardResult {
  simulation: SimulationStateRead | undefined
  isLoading: boolean
  error: unknown
  refetch: () => void
  /** Non-null means: render <Navigate to={redirectTo} replace /> instead of this screen. */
  redirectTo: string | null
}

// Every /arena/:id* route calls this once, with its own screen name, to
// decide whether it's still the current step for this simulation. Covers
// direct URL visits, hard refresh, and a phase that moved on since the
// page last rendered — never trusts local/Zustand state once a simulation
// exists (see docs/Design/FRONTEND_V2_DESIGN_SYSTEM.md's route-guard
// requirement).
export function useSimulationRouteGuard(
  simulationId: string,
  screen: ArenaScreen,
): SimulationGuardResult {
  const query = useSimulation(simulationId)
  const phase = query.data?.current_phase
  const redirectTo =
    phase && !ALLOWED_PHASES[screen].includes(phase) ? arenaPathForPhase(simulationId, phase) : null

  return {
    simulation: query.data,
    isLoading: query.isLoading,
    error: query.error,
    refetch: () => query.refetch(),
    redirectTo,
  }
}
