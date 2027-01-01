import { motion } from 'framer-motion'
import { ArrowUpRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Button } from '../../components/Button'
import { Wordmark } from '../../components/Logo'
import { JUDGE_PERSONAS, judgeAssetUrl } from '../../lib/judgeAssets'
import { HeroShowcaseCard } from './components/HeroShowcaseCard'
import { JudgeShowcaseCard } from './components/JudgeShowcaseCard'
import { STEPS } from './landingContent'

const fadeUp = {
  initial: { opacity: 0, y: 18 },
  animate: { opacity: 1, y: 0 },
}

export function LandingPage() {
  return (
    <div className="pf-atmosphere min-h-screen text-text-primary">
      <header className="sticky top-0 z-20 border-b border-transparent bg-canvas/70 backdrop-blur-md">
        <div className="mx-auto flex max-w-(--pf-max-width) items-center justify-between gap-6 px-5 py-5 sm:px-8">
          <Wordmark size="sm" />
          <nav className="hidden items-center gap-8 text-sm text-text-secondary md:flex">
            <a href="#how-it-works" className="transition-colors hover:text-text-primary">
              How it works
            </a>
            <a href="#judges" className="transition-colors hover:text-text-primary">
              Meet the judges
            </a>
          </nav>
          <Link to="/auth">
            <Button>
              Enter the arena <ArrowUpRight size={16} />
            </Button>
          </Link>
        </div>
      </header>

      {/* ------------------------------- HERO ------------------------------ */}
      <section className="relative overflow-hidden">
        {/* The wide "desk" asset doubles as the arena environment behind
            the product shot — masked and dimmed so it reads as depth, not
            as a photo. */}
        <img
          src={judgeAssetUrl('skeptical_vc', 'desk')}
          alt=""
          aria-hidden
          className="pointer-events-none absolute top-0 right-0 hidden h-full w-[62%] object-cover opacity-[0.28] grayscale lg:block"
          style={{
            maskImage: 'radial-gradient(70% 80% at 62% 42%, black 25%, transparent 78%)',
            WebkitMaskImage: 'radial-gradient(70% 80% at 62% 42%, black 25%, transparent 78%)',
          }}
        />
        {/* Layered stage lighting: an overhead wash, a red rim from the
            right, and an elliptical floor pool under the product shot.
            The rim glow breathes very slowly — frozen under
            prefers-reduced-motion by the global override in index.css. */}
        <div
          aria-hidden
          className="absolute inset-0 motion-safe:animate-[pf-hero-breathe_14s_ease-in-out_infinite]"
          style={{
            background:
              'radial-gradient(50rem 26rem at 72% -8%, rgba(229,52,43,0.3), transparent 62%),' +
              'radial-gradient(30rem 20rem at 50% -14%, rgba(255,255,255,0.07), transparent 65%),' +
              'radial-gradient(44rem 12rem at 72% 92%, rgba(229,52,43,0.16), transparent 70%)',
          }}
        />
        <div
          aria-hidden
          className="absolute inset-x-0 bottom-0 h-40"
          style={{ background: 'linear-gradient(180deg, transparent, var(--pf-bg-deep))' }}
        />

        <div className="relative mx-auto grid max-w-(--pf-max-width) items-center gap-14 px-5 pt-14 pb-20 sm:px-8 lg:grid-cols-[1.05fr_1fr] lg:gap-10 lg:pt-20 lg:pb-28">
          <motion.div {...fadeUp} transition={{ duration: 0.5 }}>
            <p className="pf-eyebrow pf-eyebrow-red mb-6">Your idea. Under pressure.</p>
            <h1 className="pf-display text-(length:--pf-text-display) text-text-primary">
              <motion.span
                className="block"
                initial={{ opacity: 0, y: 14 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.5, delay: 0.05 }}
              >
                Great pitches
              </motion.span>
              <motion.span
                className="block"
                initial={{ opacity: 0, y: 14 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.5, delay: 0.14 }}
              >
                aren't born.
              </motion.span>
              <motion.span
                className="block"
                initial={{ opacity: 0, y: 14 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.5, delay: 0.23 }}
              >
                They're <span className="text-red-500">forged.</span>
              </motion.span>
            </h1>
            <motion.p
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.5, delay: 0.34 }}
              className="mt-7 max-w-md text-lg leading-relaxed text-text-secondary"
            >
              Pitch to AI judges. Defend your idea. Turn tough feedback into your unfair advantage.
            </motion.p>
            <motion.div
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.5, delay: 0.42 }}
              className="mt-9 flex flex-wrap gap-4"
            >
              <Link to="/auth">
                <Button size="lg" className="group">
                  Start your pitch{' '}
                  <ArrowUpRight
                    size={18}
                    className="transition-transform duration-200 group-hover:translate-x-0.5 group-hover:-translate-y-0.5"
                  />
                </Button>
              </Link>
              <a href="#how-it-works">
                <Button size="lg" variant="secondary">
                  How it works
                </Button>
              </a>
            </motion.div>
            <motion.p
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ duration: 0.5, delay: 0.5 }}
              className="pf-meta mt-8"
            >
              Practice. Get challenged. Come back stronger.
            </motion.p>
          </motion.div>

          <HeroShowcaseCard />
        </div>
      </section>

      {/* ---------------------------- HOW IT WORKS -------------------------- */}
      <section id="how-it-works" className="relative mx-auto max-w-(--pf-max-width) px-5 py-24 sm:px-8">
        <motion.div
          initial={{ opacity: 0, y: 14 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, margin: '-60px' }}
          transition={{ duration: 0.4 }}
          className="mb-12 max-w-xl"
        >
          <p className="pf-eyebrow pf-eyebrow-red mb-3">How it works</p>
          <h2 className="pf-display text-(length:--pf-text-h1) text-text-primary">
            Three rounds. One sharper pitch.
          </h2>
        </motion.div>

        <div className="grid gap-5 md:grid-cols-3">
          {STEPS.map((step, index) => (
            <motion.div
              key={step.n}
              initial={{ opacity: 0, y: 18 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, margin: '-60px' }}
              transition={{ duration: 0.4, delay: index * 0.1 }}
              className="group relative overflow-hidden rounded-lg border border-border-subtle bg-surface/60 p-7 transition-all duration-300 hover:border-red-500/35 hover:bg-surface sm:p-8"
            >
              <div
                aria-hidden
                className="absolute -top-10 -right-10 h-32 w-32 rounded-full bg-red-500/0 blur-2xl transition-colors duration-500 group-hover:bg-red-500/10"
              />
              <div className="relative flex items-center justify-between">
                <span className="font-display text-3xl font-black text-red-500/80 transition-colors duration-300 group-hover:text-red-500">
                  {step.n}
                </span>
                <span className="flex h-10 w-10 items-center justify-center rounded-full border border-border-default text-text-tertiary transition-all duration-300 group-hover:border-red-500/40 group-hover:text-red-400">
                  <step.icon size={17} />
                </span>
              </div>
              <h3 className="relative mt-6 text-sm font-bold tracking-[0.12em] text-text-primary uppercase">
                {step.title}
              </h3>
              <p className="relative mt-2.5 text-sm leading-relaxed text-text-secondary">
                {step.body}
              </p>
              {index < STEPS.length - 1 && (
                <div
                  aria-hidden
                  className="absolute top-1/2 -right-2.5 hidden h-px w-5 bg-gradient-to-r from-border-default to-transparent md:block"
                />
              )}
            </motion.div>
          ))}
        </div>
      </section>

      {/* ------------------------------ JUDGES ------------------------------ */}
      <section id="judges" className="mx-auto max-w-(--pf-max-width) px-5 pb-24 sm:px-8">
        <motion.div
          initial={{ opacity: 0, y: 14 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, margin: '-60px' }}
          transition={{ duration: 0.4 }}
          className="mb-10 flex flex-wrap items-end justify-between gap-4"
        >
          <div>
            <p className="pf-eyebrow pf-eyebrow-red mb-3">Meet the judges</p>
            <h2 className="pf-display text-(length:--pf-text-h1) text-text-primary">
              Three rooms. Three kinds of pressure.
            </h2>
          </div>
          <p className="max-w-xs text-sm text-text-tertiary">
            Hover a judge to hear their opening line.
          </p>
        </motion.div>

        <div className="grid gap-5 sm:grid-cols-3">
          {JUDGE_PERSONAS.map((persona, index) => (
            <JudgeShowcaseCard key={persona} persona={persona} index={index} />
          ))}
        </div>
      </section>

      {/* ------------------------------ CLOSER ------------------------------ */}
      <section className="relative overflow-hidden border-t border-border-subtle py-28">
        <div
          aria-hidden
          className="absolute inset-0"
          style={{
            background:
              'radial-gradient(46rem 26rem at 50% -8%, var(--pf-red-glow-soft), transparent 68%),' +
              'radial-gradient(60rem 30rem at 50% 118%, rgba(229,52,43,0.08), transparent 70%)',
          }}
        />
        <motion.div
          initial={{ opacity: 0, y: 18 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, margin: '-80px' }}
          transition={{ duration: 0.5 }}
          className="relative mx-auto max-w-4xl px-5 text-center sm:px-8"
        >
          <p className="font-editorial text-4xl leading-tight text-text-primary sm:text-6xl">
            Your toughest room. Before the real one.
          </p>
          <div aria-hidden className="mx-auto mt-8 h-0.5 w-20 rounded-full bg-red-500" />
          <p className="mx-auto mt-6 max-w-md text-text-secondary">
            No slides to hide behind. No script to fall back on. Just your idea, and a judge who
            won't let it slide.
          </p>
          <div className="mt-10">
            <Link to="/auth">
              <Button size="lg" className="group shadow-[0_0_50px_-10px_var(--pf-red-glow)]">
                Step into the arena{' '}
                <ArrowUpRight
                  size={18}
                  className="transition-transform duration-200 group-hover:translate-x-0.5 group-hover:-translate-y-0.5"
                />
              </Button>
            </Link>
          </div>
        </motion.div>
      </section>

      <footer className="border-t border-border-subtle px-5 py-8 sm:px-8">
        <div className="mx-auto flex max-w-(--pf-max-width) flex-wrap items-center justify-between gap-4">
          <Wordmark size="sm" />
          <p className="pf-meta">Better founders. Brighter tomorrows.</p>
        </div>
      </footer>
    </div>
  )
}
