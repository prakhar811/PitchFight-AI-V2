import { useState, type FormEvent } from 'react'
import { motion } from 'framer-motion'
import { ArrowLeft, ArrowRight } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { Button } from '../../components/Button'
import { ErrorState } from '../../components/ErrorState'
import { Input } from '../../components/Input'
import { Wordmark } from '../../components/Logo'
import { isApiError } from '../../lib/apiError'
import { judgeAssetUrl } from '../../lib/judgeAssets'
import { useLogin, useRegister } from './useAuth'

type Mode = 'sign-in' | 'register'

export function AuthPage() {
  const [mode, setMode] = useState<Mode>('sign-in')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const navigate = useNavigate()

  const login = useLogin()
  const register = useRegister()

  const pending = login.isPending || register.isPending
  const error = login.error ?? register.error

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (mode === 'register') {
      await register.mutateAsync({ email, password })
    }
    await login.mutateAsync({ email, password })
    navigate('/dashboard')
  }

  return (
    <div className="pf-atmosphere grid min-h-screen lg:grid-cols-[1.15fr_1fr]">
      {/* ----------------------- cinematic left panel ---------------------- */}
      <section className="relative hidden overflow-hidden border-r border-border-subtle lg:block">
        <img
          src={judgeAssetUrl('skeptical_vc', 'desk')}
          alt=""
          aria-hidden
          className="absolute inset-0 h-full w-full object-cover opacity-70 grayscale"
        />
        <div
          aria-hidden
          className="absolute inset-0"
          style={{
            background:
              'radial-gradient(34rem 26rem at 52% -6%, rgba(255,255,255,0.22), transparent 62%),' +
              'radial-gradient(45rem 35rem at 82% 108%, rgba(229,52,43,0.3), transparent 66%),' +
              'linear-gradient(180deg, rgba(8,8,10,0.28) 0%, rgba(8,8,10,0.62) 55%, rgba(8,8,10,0.95) 100%)',
          }}
        />

        <div className="relative flex h-full flex-col justify-between p-10 xl:p-14">
          <div className="flex items-start justify-between gap-6">
            <div>
              <Link
                to="/"
                className="mb-5 inline-flex items-center gap-1.5 text-sm text-text-tertiary transition-colors hover:text-text-primary"
              >
                <ArrowLeft size={15} /> Back to home
              </Link>
              <Wordmark />
            </div>
            <p className="pf-meta text-right leading-relaxed">
              Ideas
              <br />
              beat
              <br />
              excuses
            </p>
          </div>

          <div>
            <motion.h1
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.5 }}
              className="pf-display text-(length:--pf-text-display) text-text-primary"
            >
              Enter the
              <br />
              <span className="text-red-500">arena.</span>
            </motion.h1>
            <p className="mt-6 max-w-md text-lg text-text-secondary">
              Practice under pressure. Pitch with confidence.
            </p>
          </div>

          <div className="flex items-center gap-4">
            <span aria-hidden className="h-0.5 w-14 rounded-full bg-red-500" />
            <p className="text-sm text-text-tertiary">
              Every great pitch starts with showing up.
            </p>
          </div>
        </div>
      </section>

      {/* --------------------------- form panel ---------------------------- */}
      <section className="flex items-center justify-center px-5 py-12 sm:px-10">
        <motion.div
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4 }}
          className="w-full max-w-md"
        >
          <div className="mb-8 flex items-center justify-between lg:hidden">
            <Wordmark size="sm" />
            <Link
              to="/"
              className="flex items-center gap-1.5 text-sm text-text-tertiary transition-colors hover:text-text-primary"
            >
              <ArrowLeft size={15} /> Back
            </Link>
          </div>

          <div className="pf-panel p-7 sm:p-9">
            <div
              role="tablist"
              aria-label="Authentication mode"
              className="mb-8 grid grid-cols-2 border-b border-border-subtle"
            >
              {(
                [
                  ['sign-in', 'Sign in'],
                  ['register', 'Create account'],
                ] as const
              ).map(([value, label]) => (
                <button
                  key={value}
                  role="tab"
                  type="button"
                  aria-selected={mode === value}
                  onClick={() => setMode(value)}
                  className={`relative -mb-px px-3 pb-3.5 text-sm font-semibold transition-colors ${
                    mode === value ? 'text-text-primary' : 'text-text-tertiary hover:text-text-secondary'
                  }`}
                >
                  {label}
                  {mode === value && (
                    <motion.span
                      layoutId="auth-tab-underline"
                      className="absolute inset-x-0 -bottom-px h-0.5 rounded-full bg-red-500"
                      transition={{ duration: 0.25 }}
                    />
                  )}
                </button>
              ))}
            </div>

            <h2 className="pf-display text-3xl text-text-primary">
              {mode === 'sign-in' ? 'Welcome back to the arena.' : 'Your first round starts here.'}
            </h2>
            <p className="mt-2.5 text-sm text-text-secondary">
              {mode === 'sign-in'
                ? 'Pick up where your last pitch left off.'
                : 'Create an account to start your pitch journey.'}
            </p>

            <form onSubmit={handleSubmit} className="mt-7 flex flex-col gap-5">
              <Input
                label="Email"
                type="email"
                required
                placeholder="founder@example.com"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                autoComplete="email"
              />
              <Input
                label="Password"
                type="password"
                required
                minLength={8}
                placeholder="At least 8 characters"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete={mode === 'sign-in' ? 'current-password' : 'new-password'}
              />

              {error && (
                <ErrorState
                  error={error}
                  fallbackMessage={
                    isApiError(error) && error.kind === 'conflict'
                      ? 'An account with that email already exists.'
                      : isApiError(error) && error.kind === 'unauthorized'
                        ? 'Incorrect email or password.'
                        : 'Something went wrong. Please try again.'
                  }
                />
              )}

              <Button type="submit" size="lg" disabled={pending} className="mt-1 w-full">
                {pending ? 'Please wait…' : mode === 'sign-in' ? 'Sign in' : 'Create account'}
                {!pending && <ArrowRight size={18} />}
              </Button>
            </form>

            <button
              type="button"
              className="mt-6 text-sm text-text-tertiary transition-colors hover:text-text-primary"
              onClick={() => setMode(mode === 'sign-in' ? 'register' : 'sign-in')}
            >
              {mode === 'sign-in' ? (
                <>
                  Don't have an account? <span className="text-red-400">Create one</span>
                </>
              ) : (
                <>
                  Already in the arena? <span className="text-red-400">Sign in</span>
                </>
              )}
            </button>
          </div>
        </motion.div>
      </section>
    </div>
  )
}
