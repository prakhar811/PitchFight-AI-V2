import { Fragment } from 'react'
import { Input } from '../../components/Input'
import { Textarea } from '../../components/Textarea'
import type { PitchCreate } from '../../types/api'
import { maxFieldChars, PITCH_FIELDS } from './pitchFields'

export function PitchForm({
  values,
  errors,
  onChange,
}: {
  values: PitchCreate
  errors: Record<string, string>
  onChange: (key: keyof PitchCreate, value: string) => void
}) {
  // A single, quiet divider the moment the required fields give way to
  // optional ones — keeps the "core vs. extra ammunition" mental model
  // readable without adding real structure to the data. Computed once per
  // render (not mutated during the map) so it stays predictable.
  const firstOptionalIndex = PITCH_FIELDS.findIndex((field) => !field.required)

  return (
    <div className="grid gap-6 sm:grid-cols-2">
      {PITCH_FIELDS.map((field, index) => {
        const value = values[field.key] ?? ''
        const overLimit = value.length > field.softLimit
        const counter = (
          <span className={overLimit ? 'text-warning-500' : undefined}>
            {value.length}/{field.softLimit}
          </span>
        )
        const showDivider = index === firstOptionalIndex

        return (
          <Fragment key={field.key}>
            {showDivider && (
              <div className="sm:col-span-2 -mt-1 flex items-center gap-3 pt-1">
                <span className="pf-meta shrink-0">Optional — more to interrogate</span>
                <span aria-hidden className="h-px flex-1 bg-border-subtle" />
              </div>
            )}
            <div className={field.multiline ? 'sm:col-span-2' : ''}>
              {field.multiline ? (
                <Textarea
                  label={field.label}
                  required={field.required}
                  placeholder={field.placeholder}
                  value={value}
                  maxLength={maxFieldChars(field.key)}
                  rows={3}
                  onChange={(event) => onChange(field.key, event.target.value)}
                  error={errors[field.key]}
                  hint={counter}
                />
              ) : (
                <Input
                  label={field.label}
                  required={field.required}
                  placeholder={field.placeholder}
                  value={value}
                  maxLength={maxFieldChars(field.key)}
                  onChange={(event) => onChange(field.key, event.target.value)}
                  error={errors[field.key]}
                />
              )}
            </div>
          </Fragment>
        )
      })}
    </div>
  )
}
