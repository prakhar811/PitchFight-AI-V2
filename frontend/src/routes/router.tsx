import { lazy, Suspense, type ReactNode } from 'react'
import { createBrowserRouter, RouterProvider } from 'react-router-dom'
import { AppShell } from '../app/AppShell'
import { ProtectedRoute } from '../app/ProtectedRoute'
import { LoadingState } from '../components/LoadingState'

const LandingPage = lazy(() =>
  import('../features/landing/LandingPage').then((m) => ({ default: m.LandingPage })),
)
const AuthPage = lazy(() =>
  import('../features/auth/AuthPage').then((m) => ({ default: m.AuthPage })),
)
const DashboardPage = lazy(() =>
  import('../features/dashboard/DashboardPage').then((m) => ({ default: m.DashboardPage })),
)
const PitchSetupPage = lazy(() =>
  import('../features/arena/PitchSetupPage').then((m) => ({ default: m.PitchSetupPage })),
)
const JudgeSelectionPage = lazy(() =>
  import('../features/arena/JudgeSelectionPage').then((m) => ({ default: m.JudgeSelectionPage })),
)
const ReadyCheckPage = lazy(() =>
  import('../features/arena/ReadyCheckPage').then((m) => ({ default: m.ReadyCheckPage })),
)
const ArenaPage = lazy(() =>
  import('../features/arena/ArenaPage').then((m) => ({ default: m.ArenaPage })),
)
const RetryPage = lazy(() =>
  import('../features/retry/RetryPage').then((m) => ({ default: m.RetryPage })),
)
const ScorePage = lazy(() =>
  import('../features/score/ScorePage').then((m) => ({ default: m.ScorePage })),
)
const DealPage = lazy(() =>
  import('../features/deal/DealPage').then((m) => ({ default: m.DealPage })),
)
const ReportPage = lazy(() =>
  import('../features/report/ReportPage').then((m) => ({ default: m.ReportPage })),
)
const HistoryPage = lazy(() =>
  import('../features/history/HistoryPage').then((m) => ({ default: m.HistoryPage })),
)
const ReplayPage = lazy(() =>
  import('../features/history/ReplayPage').then((m) => ({ default: m.ReplayPage })),
)

function withSuspense(element: ReactNode) {
  return <Suspense fallback={<LoadingState />}>{element}</Suspense>
}

const router = createBrowserRouter([
  { path: '/', element: withSuspense(<LandingPage />) },
  { path: '/auth', element: withSuspense(<AuthPage />) },
  {
    element: <ProtectedRoute />,
    children: [
      {
        element: <AppShell />,
        children: [
          { path: '/dashboard', element: withSuspense(<DashboardPage />) },
          { path: '/arena/new/pitch', element: withSuspense(<PitchSetupPage />) },
          { path: '/arena/new/judge', element: withSuspense(<JudgeSelectionPage />) },
          { path: '/arena/new/ready', element: withSuspense(<ReadyCheckPage />) },
          { path: '/arena/:simulationId', element: withSuspense(<ArenaPage />) },
          { path: '/arena/:simulationId/retry', element: withSuspense(<RetryPage />) },
          { path: '/arena/:simulationId/score', element: withSuspense(<ScorePage />) },
          { path: '/arena/:simulationId/deal', element: withSuspense(<DealPage />) },
          { path: '/arena/:simulationId/report', element: withSuspense(<ReportPage />) },
          { path: '/history', element: withSuspense(<HistoryPage />) },
          { path: '/history/:simulationId', element: withSuspense(<ReplayPage />) },
        ],
      },
    ],
  },
])

export function AppRouter() {
  return <RouterProvider router={router} />
}
