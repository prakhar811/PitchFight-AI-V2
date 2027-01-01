import type { ButtonHTMLAttributes } from 'react'

type Variant = 'primary' | 'secondary' | 'ghost' | 'destructive'
type Size = 'md' | 'lg'

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
  size?: Size
}

const VARIANT_CLASSES: Record<Variant, string> = {
  primary:
    'bg-red-500 text-white shadow-[0_10px_30px_-12px_var(--pf-red-glow)] hover:bg-red-600 hover:shadow-[0_0_28px_-4px_var(--pf-red-glow)] active:scale-[0.985]',
  secondary:
    'border border-border-default bg-surface/70 text-text-primary hover:border-border-strong hover:bg-surface-2',
  ghost: 'text-text-secondary hover:bg-surface/70 hover:text-text-primary',
  destructive:
    'border border-red-500/60 bg-transparent text-red-400 hover:bg-red-500 hover:text-white',
}

const SIZE_CLASSES: Record<Size, string> = {
  md: 'min-h-11 px-5 text-sm',
  lg: 'min-h-13 px-7 text-base',
}

export function Button({
  variant = 'primary',
  size = 'md',
  className = '',
  disabled,
  ...props
}: ButtonProps) {
  return (
    <button
      {...props}
      disabled={disabled}
      className={`inline-flex items-center justify-center gap-2 rounded-md font-semibold transition-all duration-200 disabled:cursor-not-allowed disabled:opacity-40 disabled:shadow-none ${SIZE_CLASSES[size]} ${VARIANT_CLASSES[variant]} ${className}`}
    />
  )
}
