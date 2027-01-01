import { AnimatePresence, motion } from 'framer-motion'
import { Check } from 'lucide-react'
import { eventTypeLabel, formatEventTime } from '../simulation/conversationLabels'
import type { ConversationEventRead } from '../../types/api'

// Vertical timeline per reference 09: a connecting rule with a node per
// event — completed nodes carry a green check, the newest node is a red
// live ring. Sourced entirely from GET /simulations/{id}/conversation and
// ordered by real `sequence`; never invents upcoming rounds.
export function BattleLog({ events }: { events: ConversationEventRead[] }) {
  if (events.length === 0) {
    return <p className="text-sm text-text-tertiary">The log fills in as the round begins.</p>
  }

  const latestSequence = events[events.length - 1]?.sequence

  return (
    <ol className="relative flex max-h-[26rem] flex-col gap-4 overflow-y-auto pr-1">
      <AnimatePresence initial={false}>
        {events.map((event, index) => {
          const isLatest = event.sequence === latestSequence
          const attackTag =
            typeof event.metadata.attack_tag === 'string' ? event.metadata.attack_tag : null
          return (
            <motion.li
              key={event.sequence}
              layout
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.22 }}
              className="relative flex gap-3 pl-0.5"
            >
              {/* connector */}
              {index < events.length - 1 && (
                <span
                  aria-hidden
                  className="absolute top-6 bottom-[-1rem] left-[10px] w-px bg-border-subtle"
                />
              )}
              <span
                aria-hidden
                className={`relative z-10 mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border ${
                  isLatest
                    ? 'border-red-500 bg-canvas shadow-[0_0_12px_var(--pf-red-glow)]'
                    : 'border-success-500/50 bg-success-500/10'
                }`}
              >
                {isLatest ? (
                  <span className="h-1.5 w-1.5 rounded-full bg-red-500" />
                ) : (
                  <Check size={11} className="text-success-500" strokeWidth={3} />
                )}
              </span>

              <div className="min-w-0 flex-1">
                <div className="flex items-baseline justify-between gap-2">
                  <span
                    className={`text-sm font-semibold ${isLatest ? 'text-red-400' : 'text-text-primary'}`}
                  >
                    {eventTypeLabel(event.event_type)}
                    {event.round !== null ? ` · Round ${event.round}` : ''}
                  </span>
                  <span className="shrink-0 text-[11px] text-text-tertiary">
                    {formatEventTime(event.created_at)}
                  </span>
                </div>
                {event.content && (
                  <p className="mt-0.5 line-clamp-2 text-xs leading-relaxed text-text-secondary">
                    {event.content}
                  </p>
                )}
                {attackTag && (
                  <span className="mt-1.5 inline-block rounded border border-border-default px-1.5 py-0.5 text-[9px] font-semibold tracking-[0.1em] text-text-tertiary uppercase">
                    {attackTag}
                  </span>
                )}
              </div>
            </motion.li>
          )
        })}
      </AnimatePresence>
    </ol>
  )
}
