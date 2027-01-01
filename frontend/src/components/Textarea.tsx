import type { ReactNode, TextareaHTMLAttributes } from 'react'

interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label: string
  error?: string
  hint?: ReactNode
}

export function Textarea({ label, error, hint, id, className = '', ...props }: TextareaProps) {
  const fieldId = id ?? label.toLowerCase().replace(/\s+/g, '-')
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-baseline justify-between gap-3">
        <label htmlFor={fieldId} className="text-sm font-medium text-text-primary">
          {label}
        </label>
        {hint && <span className="text-xs text-text-tertiary">{hint}</span>}
      </div>
      <textarea
        id={fieldId}
        {...props}
        className={`min-h-24 resize-y rounded-md border bg-deep/60 px-3.5 py-3 text-text-primary transition-colors duration-200 outline-none placeholder:text-text-tertiary ${
          error
            ? 'border-red-500'
            : 'border-border-default hover:border-border-strong focus:border-red-500'
        } ${className}`}
        aria-invalid={Boolean(error)}
        aria-describedby={error ? `${fieldId}-error` : undefined}
      />
      {error && (
        <p id={`${fieldId}-error`} className="text-xs text-red-400">
          {error}
        </p>
      )}
    </div>
  )
}
