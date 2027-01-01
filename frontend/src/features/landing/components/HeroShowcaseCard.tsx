import {
  motion,
  useMotionValue,
  useReducedMotion,
  useSpring,
  useTransform,
} from 'framer-motion'
import type { MouseEvent } from 'react'
import {
  JUDGE_DISPLAY_NAME,
  JUDGE_PERSONAS,
  judgeAssetUrl,
} from '../../../lib/judgeAssets'
import { JUDGE_SIGNATURE_QUESTION, MAX_BATTLE_ROUNDS } from '../landingContent'
import { Waveform } from './Waveform'

// The hero "product shot" — a composed pitch-room panel built entirely
// from real judge assets and real product facts (6 rounds, 3 personas),
// with a light cursor-reactive tilt for depth. The tilt is capped at a
// few degrees and fully disabled under prefers-reduced-motion.
export function HeroShowcaseCard() {
  const prefersReducedMotion = useReducedMotion()

  const mouseX = useMotionValue(0)
  const mouseY = useMotionValue(0)
  const springX = useSpring(mouseX, { stiffness: 150, damping: 20, mass: 0.5 })
  const springY = useSpring(mouseY, { stiffness: 150, damping: 20, mass: 0.5 })
  const rotateX = useTransform(springY, [-0.5, 0.5], [4, -4])
  const rotateY = useTransform(springX, [-0.5, 0.5], [-4, 4])
  const glowX = useTransform(springX, [-0.5, 0.5], ['20%', '80%'])
  const glowY = useTransform(springY, [-0.5, 0.5], ['20%', '80%'])
  // Computed unconditionally (rules of hooks) — the element itself is what
  // gets conditionally rendered under prefers-reduced-motion, not the hook.
  const glowBackground = useTransform(
    [glowX, glowY],
    ([x, y]) => `radial-gradient(16rem 12rem at ${x} ${y}, var(--pf-red-glow-soft), transparent 70%)`,
  )

  function handleMouseMove(event: MouseEvent<HTMLDivElement>) {
    if (prefersReducedMotion) return
    const bounds = event.currentTarget.getBoundingClientRect()
    mouseX.set((event.clientX - bounds.left) / bounds.width - 0.5)
    mouseY.set((event.clientY - bounds.top) / bounds.height - 0.5)
  }

  function handleMouseLeave() {
    mouseX.set(0)
    mouseY.set(0)
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 26 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.6, delay: 0.15 }}
      className="relative"
      style={{ perspective: 1200 }}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
    >
      <div
        aria-hidden
        className="absolute -inset-x-10 -top-10 h-24 rounded-[50%] bg-red-500/25 blur-3xl"
      />

      <motion.div
        className="pf-panel relative overflow-hidden p-5"
        style={
          prefersReducedMotion
            ? undefined
            : { rotateX, rotateY, transformStyle: 'preserve-3d' }
        }
      >
        {/* Cursor-follow glow — subtle, additive, never the only light source. */}
        {!prefersReducedMotion && (
          <motion.div
            aria-hidden
            className="pointer-events-none absolute inset-0 opacity-40"
            style={{ background: glowBackground }}
          />
        )}

        <div className="relative mb-4 flex items-center justify-between">
          <span className="pf-meta">The pitch room</span>
          <span className="flex items-center gap-2 text-[11px] font-semibold tracking-wider text-red-500 uppercase">
            <span className="h-1.5 w-1.5 rounded-full bg-red-500 motion-safe:animate-pulse" />
            Live session
          </span>
        </div>

        <div className="relative flex gap-4">
          <div className="relative h-28 w-24 shrink-0 overflow-hidden rounded-md sm:h-32 sm:w-28">
            <img
              src={judgeAssetUrl('skeptical_vc', 'avatar')}
              alt=""
              className="h-full w-full object-cover grayscale"
            />
            <div className="pf-scrim" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center justify-between gap-2">
              <p className="font-display text-lg font-bold text-red-500">The Skeptical VC</p>
              <span className="pf-meta shrink-0">
                Round 2 <span className="text-text-tertiary/70">/ {MAX_BATTLE_ROUNDS}</span>
              </span>
            </div>
            <p className="pf-meta mt-0.5">Venture capital investor</p>
            <p className="mt-3 text-base leading-snug text-text-primary sm:text-lg">
              “{JUDGE_SIGNATURE_QUESTION.skeptical_vc}”
            </p>
            <Waveform className="mt-3" />
          </div>
        </div>

        <div className="relative mt-5 grid grid-cols-3 gap-2">
          {JUDGE_PERSONAS.map((persona, index) => (
            <div
              key={persona}
              className={`flex items-center gap-2 rounded-md border p-2 transition-colors duration-300 ${
                index === 0
                  ? 'border-red-500/70 bg-red-500/5'
                  : 'border-border-subtle bg-surface-2/60'
              }`}
            >
              <img
                src={judgeAssetUrl(persona, 'avatar')}
                alt=""
                className="h-8 w-8 shrink-0 rounded object-cover grayscale"
              />
              <span className="truncate text-[11px] leading-tight text-text-secondary">
                {JUDGE_DISPLAY_NAME[persona].replace('The ', '')}
              </span>
            </div>
          ))}
        </div>

        <div className="relative mt-5 flex items-end justify-between rounded-md border border-border-subtle bg-deep/70 p-4">
          <div>
            <p className="pf-meta">Sample scorecard</p>
            <p className="mt-1 font-display text-4xl font-black text-text-primary">
              82<span className="text-xl text-text-tertiary"> / 100</span>
            </p>
          </div>
          <div className="space-y-1 text-right text-xs">
            <p className="text-text-secondary">
              Clarity <span className="ml-2 font-semibold text-success-500">Strong</span>
            </p>
            <p className="text-text-secondary">
              Market story <span className="ml-2 font-semibold text-red-400">Needs work</span>
            </p>
          </div>
        </div>
      </motion.div>
    </motion.div>
  )
}
