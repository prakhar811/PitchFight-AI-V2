import { motion } from 'framer-motion'
import { Check } from 'lucide-react'
import {
  JUDGE_DISPLAY_NAME,
  JUDGE_FOCUS_TAGS,
  judgeAssetUrl,
  type JudgePersonaType,
} from '../../lib/judgeAssets'
import type { JudgePersonaRead } from '../../types/api'

// Portrait-dominant selection card per reference 03: the image carries
// most of the card, copy sits on a scrim below, and the selected state is
// a 2px red ring plus a restrained glow.
export function JudgeCard({
  persona,
  selected,
  onSelect,
}: {
  persona: JudgePersonaRead
  selected: boolean
  onSelect: () => void
}) {
  const focusTags = JUDGE_FOCUS_TAGS[persona.persona_type as JudgePersonaType] ?? []
  // Display name stays consistent with every other screen ("The Skeptical
  // VC"), falling back to the backend's catalog name for any persona the
  // frontend doesn't have a canonical label for.
  const displayName = JUDGE_DISPLAY_NAME[persona.persona_type as JudgePersonaType] ?? persona.name

  return (
    <motion.button
      type="button"
      role="radio"
      aria-checked={selected}
      onClick={onSelect}
      whileTap={{ scale: 0.99 }}
      className={`group relative flex flex-col overflow-hidden rounded-lg border text-left transition-all duration-200 ${
        selected
          ? 'pf-selected border-red-500 bg-surface'
          : 'border-border-subtle bg-surface hover:border-border-strong'
      }`}
    >
      <div className="relative h-64 overflow-hidden sm:h-72">
        <img
          src={judgeAssetUrl(persona.persona_type, 'standing')}
          alt={displayName}
          loading="lazy"
          className={`h-full w-full object-cover object-top transition-all duration-500 ${
            selected ? 'grayscale-0 scale-[1.02]' : 'grayscale group-hover:grayscale-0'
          }`}
        />
        <div className="pf-scrim" />
        {selected && (
          <span className="absolute top-3 right-3 flex h-7 w-7 items-center justify-center rounded-full bg-red-500 text-white shadow-[0_0_18px_var(--pf-red-glow)]">
            <Check size={15} strokeWidth={3} />
          </span>
        )}
        <h3 className="absolute inset-x-0 bottom-0 px-5 pb-4 font-display text-xl font-bold text-text-primary drop-shadow-lg">
          {displayName}
        </h3>
      </div>

      <div className="flex flex-1 flex-col gap-3 p-5">
        <p className="text-sm leading-relaxed text-text-secondary">{persona.description}</p>
        <div className="mt-auto flex flex-wrap gap-1.5 pt-1">
          {focusTags.map((tag) => (
            <span
              key={tag}
              className={`rounded border px-2 py-1 text-[10px] font-semibold tracking-[0.1em] uppercase transition-colors ${
                selected
                  ? 'border-red-500/40 bg-red-500/10 text-red-400'
                  : 'border-border-default text-text-tertiary'
              }`}
            >
              {tag}
            </span>
          ))}
        </div>
      </div>
    </motion.button>
  )
}
