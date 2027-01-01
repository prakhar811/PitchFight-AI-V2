import { useMemo, useState } from 'react'
import { ArrowRight, Clock } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Button } from '../../components/Button'
import { Card } from '../../components/Card'
import { ErrorState } from '../../components/ErrorState'
import { PageHeader } from '../../components/PageHeader'
import { useSimulationHistory } from '../simulation/api'
import { bestFinalScore } from '../simulation/bestFinalScore'
import { SimulationRow } from '../simulation/SimulationRow'
import type { SimulationStatus } from '../../types/api'

const STATUS_FILTERS: Array<{ value: SimulationStatus | 'ALL'; label: string }> = [
  { value: 'ALL', label: 'All' },
  { value: 'ACTIVE', label: 'Active' },
  { value: 'COMPLETED', label: 'Completed' },
  { value: 'ABANDONED', label: 'Abandoned' },
  { value: 'FAILED', label: 'Failed' },
]

function SkeletonRow() {
  return <div className="h-[94px] animate-pulse rounded-md border border-border-subtle bg-surface/70" />
}

export function HistoryPage() {
  const history = useSimulationHistory({ limit: 50 })
  const [statusFilter, setStatusFilter] = useState<SimulationStatus | 'ALL'>('ALL')

  const items = useMemo(() => history.data?.items ?? [], [history.data])
  const filteredItems = useMemo(() => {
    if (statusFilter === 'ALL') return items
    return items.filter((item) => item.status === statusFilter)
  }, [items, statusFilter])

  const best = bestFinalScore(items)

  return (
    <div>
      <PageHeader
        eyebrow="Pitch History"
        title="Every round you've fought."
        subtitle="Replay a battle, resume an unfinished one, or see how your story has sharpened."
        action={
          best !== null ? (
            <Card padding="sm" className="flex items-center gap-4">
              <div>
                <p className="pf-meta">Personal best</p>
                <p className="font-display text-2xl font-black text-text-primary">
                  {Math.round(best)}
                </p>
              </div>
            </Card>
          ) : undefined
        }
      />

      <div className="mb-5 flex flex-wrap items-center gap-2">
        {STATUS_FILTERS.map((filter) => (
          <button
            key={filter.value}
            onClick={() => setStatusFilter(filter.value)}
            className={`min-h-9 rounded-full border px-4 text-sm font-medium transition-all duration-200 ${
              statusFilter === filter.value
                ? 'border-red-500 bg-red-500/10 text-red-400'
                : 'border-border-default text-text-secondary hover:border-border-strong hover:text-text-primary'
            }`}
          >
            {filter.label}
          </button>
        ))}
        {history.data && (
          <p className="pf-meta ml-auto">
            {history.data.items.length} most recent loaded · filtered on this page only
          </p>
        )}
      </div>

      {history.isLoading && (
        <div className="flex flex-col gap-3">
          <SkeletonRow />
          <SkeletonRow />
          <SkeletonRow />
        </div>
      )}

      {history.isError && <ErrorState error={history.error} onRetry={() => history.refetch()} />}

      {history.data && filteredItems.length === 0 && (
        <div className="relative overflow-hidden rounded-lg border border-border-subtle bg-surface/60 px-6 py-16 text-center">
          <div
            aria-hidden
            className="absolute inset-0"
            style={{
              background:
                'radial-gradient(30rem 15rem at 50% 0%, var(--pf-red-glow-soft), transparent 70%)',
            }}
          />
          <div className="relative">
            <span className="mx-auto mb-5 flex h-14 w-14 items-center justify-center rounded-full border border-red-500/30 bg-red-500/10 text-red-500">
              <Clock size={22} />
            </span>
            <h3 className="pf-display text-2xl text-text-primary">
              {items.length === 0 ? 'No battles on record.' : 'Nothing matches this filter.'}
            </h3>
            <p className="mx-auto mt-2.5 max-w-sm text-sm leading-relaxed text-text-secondary">
              {items.length === 0
                ? 'Your finished and in-progress battles will collect here, replayable round by round.'
                : 'Try a different status to see the rest of your battles.'}
            </p>
            {items.length === 0 && (
              <Link to="/arena/new/pitch" className="mt-7 inline-block">
                <Button>
                  Enter the arena <ArrowRight size={16} />
                </Button>
              </Link>
            )}
          </div>
        </div>
      )}

      {history.data && filteredItems.length > 0 && (
        <div className="flex flex-col gap-3">
          {filteredItems.map((item) => (
            <SimulationRow key={item.id} item={item} />
          ))}
        </div>
      )}
    </div>
  )
}
