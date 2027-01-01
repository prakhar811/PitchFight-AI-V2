import { ChevronRight, Clock, LayoutDashboard, LogOut, Swords } from 'lucide-react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { LogoMark, Wordmark } from '../components/Logo'
import { ToastViewport } from '../components/ToastViewport'
import { useCurrentUser, useLogout } from '../features/auth/useAuth'

const NAV_ITEMS = [
  { to: '/dashboard', label: 'Command Center', icon: LayoutDashboard },
  { to: '/arena/new/pitch', label: 'Enter Arena', icon: Swords },
  { to: '/history', label: 'Pitch History', icon: Clock },
]

// Breadcrumb trail for the top bar, derived from the route so every
// authenticated screen gets the references' "Arena / Pitch Scorecard"
// orientation line without each page hand-rolling one.
const CRUMBS: { match: RegExp; trail: string[] }[] = [
  { match: /^\/dashboard/, trail: ['Command Center'] },
  { match: /^\/arena\/new\/pitch/, trail: ['Enter Arena', 'Your Pitch'] },
  { match: /^\/arena\/new\/judge/, trail: ['Enter Arena', 'Choose Judge'] },
  { match: /^\/arena\/new\/ready/, trail: ['Enter Arena', 'Ready Check'] },
  { match: /^\/arena\/[^/]+\/retry/, trail: ['Arena', 'Retry Coaching'] },
  { match: /^\/arena\/[^/]+\/score/, trail: ['Arena', 'Pitch Scorecard'] },
  { match: /^\/arena\/[^/]+\/deal/, trail: ['Arena', 'Deal Room'] },
  { match: /^\/arena\/[^/]+\/report/, trail: ['Arena', 'Final Report'] },
  { match: /^\/arena\/[^/]+$/, trail: ['Arena', 'Live Battle'] },
  { match: /^\/history\/[^/]+/, trail: ['Pitch History', 'Replay'] },
  { match: /^\/history/, trail: ['Pitch History'] },
]

export function AppShell() {
  const { data: user } = useCurrentUser()
  const logout = useLogout()
  const location = useLocation()

  const trail = CRUMBS.find((c) => c.match.test(location.pathname))?.trail ?? []
  const initials = user?.email?.slice(0, 2).toUpperCase() ?? '··'

  return (
    <div className="pf-atmosphere flex min-h-screen">
      <aside className="fixed inset-y-0 left-0 hidden w-(--pf-sidebar-width) flex-col justify-between border-r border-border-subtle bg-deep/80 backdrop-blur-sm md:flex">
        <div>
          <div className="px-6 py-7">
            <Wordmark />
            <p className="pf-meta mt-3">Practice. Battle. Improve.</p>
          </div>

          <nav className="mt-2 flex flex-col gap-1 px-3">
            {NAV_ITEMS.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  `group relative flex items-center gap-3 rounded-md px-3 py-2.5 text-sm transition-all duration-200 ${
                    isActive
                      ? 'bg-surface text-text-primary'
                      : 'text-text-secondary hover:bg-surface/60 hover:text-text-primary'
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    <span
                      aria-hidden
                      className={`absolute left-0 top-1/2 h-6 w-0.5 -translate-y-1/2 rounded-full transition-all duration-200 ${
                        isActive ? 'bg-red-500 shadow-[0_0_10px_var(--pf-red-glow)]' : 'bg-transparent'
                      }`}
                    />
                    <item.icon
                      size={18}
                      className={isActive ? 'text-red-500' : 'text-text-tertiary group-hover:text-text-secondary'}
                    />
                    <span className="font-medium">{item.label}</span>
                  </>
                )}
              </NavLink>
            ))}
          </nav>
        </div>

        <div className="px-4 pb-6">
          <div className="pf-panel flex items-center gap-3 p-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-border-default bg-surface-2 text-xs font-semibold text-text-primary">
              {initials}
            </span>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-text-primary">
                {user?.email?.split('@')[0] ?? 'Founder'}
              </p>
              <p className="pf-meta mt-0.5">Founder</p>
            </div>
            <button
              onClick={logout}
              aria-label="Log out"
              className="rounded-sm p-1.5 text-text-tertiary transition-colors hover:text-red-500"
            >
              <LogOut size={16} />
            </button>
          </div>
          <p className="pf-meta mt-5 leading-relaxed">
            Better founders
            <br />
            brighter tomorrows
          </p>
        </div>
      </aside>

      {/* At lg+ this column becomes exactly one viewport tall and clips —
          <main> below is the single scroll container (via flex-1 +
          overflow-y-auto), instead of the document/body scrolling. This is
          what lets an individual route (e.g. Pitch Setup) opt into an
          internal-only scroll region: without a real bounded-height
          ancestor, no descendant's height:100% chain could ever resolve.
          Below lg, nothing changes — min-h-screen + natural flow, same as
          before. */}
      <div className="flex min-h-screen w-full flex-col md:pl-(--pf-sidebar-width) lg:h-screen lg:overflow-hidden">
        <header className="sticky top-0 z-30 flex items-center justify-between gap-4 border-b border-border-subtle bg-canvas/70 px-4 py-3.5 backdrop-blur-md sm:px-6 md:px-10">
          <div className="flex min-w-0 items-center gap-2 text-sm">
            <span className="md:hidden">
              <LogoMark size={26} />
            </span>
            {trail.map((crumb, index) => (
              <span key={crumb} className="flex min-w-0 items-center gap-2">
                {index > 0 && <ChevronRight size={14} className="shrink-0 text-text-tertiary" />}
                <span
                  className={`truncate ${
                    index === trail.length - 1 ? 'text-text-primary' : 'text-text-tertiary'
                  }`}
                >
                  {crumb}
                </span>
              </span>
            ))}
          </div>
          <p className="pf-meta hidden text-right leading-relaxed lg:block">
            Pressure today.
            <br />
            Progress tomorrow.
          </p>
        </header>

        <main className="flex-1 lg:min-h-0 lg:overflow-y-auto">
          <div className="mx-auto w-full max-w-(--pf-max-width) px-4 py-7 pb-24 sm:px-6 sm:py-9 md:px-10 md:pb-12 lg:h-full">
            <Outlet />
          </div>
        </main>
      </div>

      <nav
        aria-label="Primary"
        className="fixed inset-x-0 bottom-0 z-40 flex border-t border-border-subtle bg-deep/95 backdrop-blur md:hidden"
      >
        {NAV_ITEMS.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            className={({ isActive }) =>
              `flex min-h-14 flex-1 flex-col items-center justify-center gap-1 px-2 py-2 text-[11px] transition-colors ${
                isActive ? 'text-red-500' : 'text-text-tertiary'
              }`
            }
          >
            <item.icon size={18} />
            {item.label.replace('Command ', '').replace('Pitch ', '')}
          </NavLink>
        ))}
      </nav>

      <ToastViewport />
    </div>
  )
}
