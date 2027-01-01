import { motion } from 'framer-motion'
import { ArrowRight } from 'lucide-react'
import {
  JUDGE_DISPLAY_NAME,
  JUDGE_FOCUS_TAGS,
  judgeAssetUrl,
  type JudgePersonaType,
} from '../../../lib/judgeAssets'
import { JUDGE_PRESSURE_STYLE, JUDGE_SIGNATURE_QUESTION } from '../landingContent'

// Character-driven judge card: the portrait carries the card, focus tags
// sit under it always, and the judge's signature question/pressure style
// reveals on hover/focus so each of the three feels like a distinct
// opponent rather than an interchangeable tile.
export function JudgeShowcaseCard({
  persona,
  index,
}: {
  persona: JudgePersonaType
  index: number
}) {
  return (
    <motion.article
      initial={{ opacity: 0, y: 18 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: '-60px' }}
      transition={{ duration: 0.4, delay: index * 0.08 }}
      tabIndex={0}
      className="group pf-panel relative overflow-hidden outline-none focus-visible:border-red-500"
    >
      <div className="relative h-80 overflow-hidden">
        <img
          src={judgeAssetUrl(persona, 'standing')}
          alt={JUDGE_DISPLAY_NAME[persona]}
          loading="lazy"
          className="h-full w-full object-cover object-top grayscale transition-transform duration-500 ease-out group-hover:scale-[1.06] group-focus-visible:scale-[1.06]"
        />
        <div className="pf-scrim" />

        {/* Signature question — hidden until hover/focus, slides up from
            behind the scrim so the portrait stays the hero at rest. */}
        <div className="absolute inset-x-0 bottom-0 translate-y-full p-5 opacity-0 transition-all duration-300 ease-out group-hover:translate-y-0 group-hover:opacity-100 group-focus-visible:translate-y-0 group-focus-visible:opacity-100">
          <p className="text-sm leading-snug font-medium text-text-primary italic">
            “{JUDGE_SIGNATURE_QUESTION[persona]}”
          </p>
        </div>

        <div className="absolute inset-x-0 bottom-0 p-5 transition-opacity duration-300 ease-out group-hover:opacity-0 group-focus-visible:opacity-0">
          <h3 className="font-display text-xl font-bold text-text-primary">
            {JUDGE_DISPLAY_NAME[persona]}
          </h3>
        </div>
      </div>

      <div className="flex flex-col gap-3 p-5">
        <p className="text-sm leading-relaxed text-text-secondary">
          {JUDGE_PRESSURE_STYLE[persona]}
        </p>
        <div className="flex flex-wrap gap-1.5">
          {JUDGE_FOCUS_TAGS[persona].map((tag) => (
            <span
              key={tag}
              className="rounded border border-border-default px-2 py-1 text-[10px] font-semibold tracking-[0.1em] text-text-tertiary uppercase transition-colors duration-300 group-hover:border-red-500/40 group-hover:text-red-400/90"
            >
              {tag}
            </span>
          ))}
        </div>
        <span className="mt-1 flex items-center gap-1.5 text-xs font-semibold text-text-tertiary transition-colors duration-300 group-hover:text-red-400">
          Face them <ArrowRight size={13} className="transition-transform duration-300 group-hover:translate-x-1" />
        </span>
      </div>
    </motion.article>
  )
}
