import { motion } from 'framer-motion'
import type { ReactNode } from 'react'
import { ArrowRight, Swords, Target, Trophy } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Button } from '../../components/Button'
import { Card, CardTitle } from '../../components/Card'
import { ErrorState } from '../../components/ErrorState'
import { PageHeader } from '../../components/PageHeader'
import { JudgeAvatar } from '../../components/JudgeAvatar'
import { JUDGE_DISPLAY_NAME, JUDGE_PERSONAS, judgeAssetUrl } from '../../lib/judgeAssets'
import { useCurrentUser } from '../auth/useAuth'
import { useSimulationHistory } from '../simulation/api'
import { bestFinalScore } from '../simulation/bestFinalScore'
import { SimulationRow } from '../simulation/SimulationRow'
import type { SimulationHistoryItem } from '../../types/api'

// Command Center — real backend data only. The reference's XP/rank/streak
// tiles are deliberately replaced with figures that are genuinely derivable
// from GET /simulations (battles fought, battles completed, best final
// score); nothing here is fabricated.
function deriveStats(items: SimulationHistoryItem[]) {
  const completed = items.filter((item) => item.final_score !== null)
  return {
    total: items.length,
    completed: completed.length,
    best: bestFinalScore(items),
  }
}

export function DashboardPage() {
  const { data: user } = useCurrentUser()
  const history = useSimulationHistory()
  const items = history.data?.items ?? []
  const stats = deriveStats(items)
  const activeBattle = items.find((item) => item.status === 'ACTIVE')
  // Long email local-parts would blow out the display headline, so clamp
  // what's shown without touching the underlying account data.
  const rawName = user?.email?.split('@')[0] ?? 'founder'
  const founderName = rawName.length > 14 ? `${rawName.slice(0, 14)}…` : rawName

  return (
    <div>
      <PageHeader
        eyebrow="Command Center"
        title={
          <>
            Ready for your next round,{' '}
            <span className="text-red-500">{founderName}</span>?
          </>
        }
        subtitle="Your next breakthrough starts with a tougher question."
        action={
          <Link to="/arena/new/pitch">
            <Button size="lg">
              Enter Arena <ArrowRight size={18} />
            </Button>
          </Link>
        }
      />

      {/* ------------------------- real-data stats ------------------------- */}
      <div className="mb-6 grid gap-4 sm:grid-cols-3">
        <StatTile
          icon={<Swords size={18} />}
          label="Battles fought"
          value={String(stats.total)}
          hint="Every round sharpens the story."
          index={0}
        />
        <StatTile
          icon={<Target size={18} />}
          label="Battles completed"
          value={String(stats.completed)}
          hint="Finish strong to unlock your report."
          index={1}
        />
        <StatTile
          icon={<Trophy size={18} />}
          label="Personal best"
          value={stats.best !== null ? String(Math.round(stats.best)) : '—'}
          hint={stats.best !== null ? 'A new high is within reach.' : 'Your first score lands here.'}
          index={2}
        />
      </div>

      {/* ----------------------------- hero row ---------------------------- */}
      <div className="mb-6 grid gap-5 lg:grid-cols-[1.6fr_1fr]">
        <motion.div
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35, delay: 0.05 }}
        >
          <Card accent padding="none" className="relative h-full overflow-hidden">
            <img
              src={judgeAssetUrl('skeptical_vc', 'desk')}
              alt=""
              aria-hidden
              className="absolute inset-y-0 right-0 h-full w-2/3 object-cover opacity-40 grayscale"
            />
            <div
              aria-hidden
              className="absolute inset-0"
              style={{
                background:
                  'linear-gradient(95deg, var(--pf-bg-surface) 30%, rgba(20,20,22,0.7) 58%, rgba(20,20,22,0.15) 100%)',
              }}
            />
            <div className="relative p-7 sm:p-9">
              <p className="pf-eyebrow pf-eyebrow-red mb-3">
                {activeBattle ? 'Battle in progress' : 'Next challenge'}
              </p>
              <h2 className="pf-display max-w-md text-3xl text-text-primary sm:text-4xl">
                {activeBattle
                  ? `${activeBattle.startup_name ?? 'Your pitch'} is still on the floor.`
                  : 'Put your pitch under real pressure.'}
              </h2>
              <p className="mt-3.5 max-w-sm text-sm leading-relaxed text-text-secondary">
                {activeBattle
                  ? 'A judge is still waiting on you. Pick the round back up where you left it.'
                  : 'Six unscripted rounds against an AI judge, then a dimension-by-dimension scorecard.'}
              </p>
              <div className="mt-7">
                {activeBattle ? (
                  <Link to={`/arena/${activeBattle.id}`}>
                    <Button>
                      Resume battle <ArrowRight size={16} />
                    </Button>
                  </Link>
                ) : (
                  <Link to="/arena/new/pitch">
                    <Button>
                      Start a pitch <ArrowRight size={16} />
                    </Button>
                  </Link>
                )}
              </div>
            </div>
          </Card>
        </motion.div>

        <motion.div
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35, delay: 0.12 }}
        >
          <Card className="flex h-full flex-col">
            <CardTitle>Choose your opponent</CardTitle>
            <div className="flex flex-1 flex-col gap-2.5">
              {JUDGE_PERSONAS.map((persona) => (
                <Link
                  key={persona}
                  to="/arena/new/pitch"
                  className="group flex items-center gap-3 rounded-md border border-border-subtle bg-surface-2/50 p-2.5 transition-all duration-200 hover:border-red-500/50 hover:bg-surface-2"
                >
                  <JudgeAvatar personaType={persona} size={44} />
                  <span className="min-w-0 flex-1 truncate text-sm font-medium text-text-primary">
                    {JUDGE_DISPLAY_NAME[persona]}
                  </span>
                  <ArrowRight
                    size={15}
                    className="shrink-0 text-text-tertiary transition-transform duration-200 group-hover:translate-x-0.5 group-hover:text-red-500"
                  />
                </Link>
              ))}
            </div>
          </Card>
        </motion.div>
      </div>

      {/* -------------------------- recent battles ------------------------- */}
      <motion.div
        initial={{ opacity: 0, y: 14 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.35, delay: 0.18 }}
      >
        <Card>
          <CardTitle
            action={
              items.length > 0 ? (
                <Link
                  to="/history"
                  className="flex items-center gap-1.5 text-sm text-text-secondary transition-colors hover:text-red-400"
                >
                  View all <ArrowRight size={14} />
                </Link>
              ) : undefined
            }
          >
            Recent battles
          </CardTitle>

          {history.isLoading && (
            <div className="flex flex-col gap-3">
              {[0, 1, 2].map((i) => (
                <div key={i} className="h-[84px] animate-pulse rounded-md bg-surface-2/70" />
              ))}
            </div>
          )}

          {history.isError && <ErrorState error={history.error} onRetry={() => history.refetch()} />}

          {history.data && items.length === 0 && <DashboardEmptyState />}

          {items.length > 0 && (
            <div className="flex flex-col gap-3">
              {items.slice(0, 5).map((item) => (
                <SimulationRow key={item.id} item={item} />
              ))}
            </div>
          )}
        </Card>
      </motion.div>
    </div>
  )
}

function StatTile({
  icon,
  label,
  value,
  hint,
  index,
}: {
  icon: ReactNode
  label: string
  value: string
  hint: string
  index: number
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, delay: index * 0.06 }}
    >
      <Card padding="sm" className="flex h-full items-center gap-4">
        <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-md border border-red-500/25 bg-red-500/10 text-red-500">
          {icon}
        </span>
        <div className="min-w-0">
          <p className="flex items-baseline gap-2">
            <span className="font-display text-2xl font-black text-text-primary">{value}</span>
            <span className="truncate text-sm font-medium text-text-primary">{label}</span>
          </p>
          <p className="mt-0.5 truncate text-xs text-text-tertiary">{hint}</p>
        </div>
      </Card>
    </motion.div>
  )
}

function DashboardEmptyState() {
  return (
    <div className="relative overflow-hidden rounded-md border border-border-subtle bg-deep/50 px-6 py-12 text-center">
      <div
        aria-hidden
        className="absolute inset-0"
        style={{
          background: 'radial-gradient(28rem 14rem at 50% 0%, var(--pf-red-glow-soft), transparent 70%)',
        }}
      />
      <div className="relative">
        <span className="mx-auto mb-5 flex h-14 w-14 items-center justify-center rounded-full border border-red-500/30 bg-red-500/10 text-red-500">
          <Swords size={22} />
        </span>
        <h3 className="pf-display text-2xl text-text-primary">The floor is empty.</h3>
        <p className="mx-auto mt-2.5 max-w-sm text-sm leading-relaxed text-text-secondary">
          You haven't entered the arena yet. Build a pitch, pick a judge, and find out where your
          story breaks.
        </p>
        <Link to="/arena/new/pitch" className="mt-7 inline-block">
          <Button>
            Start your first pitch <ArrowRight size={16} />
          </Button>
        </Link>
      </div>
    </div>
  )
}
