import type { HTMLAttributes, ReactNode } from 'react'

interface CardProps extends HTMLAttributes<HTMLDivElement> {
  /** Red-accented treatment for "attention" panels (deal unlocked, live battle). */
  accent?: boolean
  /** Adds a hover lift — use for clickable cards only. */
  interactive?: boolean
  padding?: 'none' | 'sm' | 'md' | 'lg'
}

const PADDING: Record<NonNullable<CardProps['padding']>, string> = {
  none: '',
  sm: 'p-4',
  md: 'p-6',
  lg: 'p-7 sm:p-8',
}

export function Card({
  accent = false,
  interactive = false,
  padding = 'md',
  className = '',
  ...props
}: CardProps) {
  return (
    <div
      {...props}
      className={`${accent ? 'pf-panel-accent' : 'pf-panel'} ${interactive ? 'pf-panel-hover' : ''} ${PADDING[padding]} ${className}`}
    />
  )
}

/** Small uppercase heading used at the top of most panels in the references. */
export function CardTitle({
  children,
  action,
}: {
  children: ReactNode
  action?: ReactNode
}) {
  return (
    <div className="mb-4 flex items-center justify-between gap-3">
      <h2 className="font-display text-base font-bold tracking-tight text-text-primary">{children}</h2>
      {action}
    </div>
  )
}
