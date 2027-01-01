import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ErrorState } from './ErrorState'
import type { ApiError } from '../lib/apiError'

describe('ErrorState', () => {
  it('shows the raw ApiError message when no fallbackMessage is given', () => {
    const error: ApiError = { kind: 'unknown', status: 500, message: 'Internal Server Error' }
    render(<ErrorState error={error} />)
    expect(screen.getByText('Internal Server Error')).toBeInTheDocument()
  })

  // Regression test: fallbackMessage previously never overrode a real
  // ApiError's own message, which would have leaked raw "Service
  // Unavailable"/"Gateway Timeout" text straight through screens that
  // explicitly pass product-native copy for 503/504.
  it('lets an explicit fallbackMessage override the raw ApiError message', () => {
    const error: ApiError = { kind: 'timeout', status: 504, message: 'Gateway Timeout' }
    render(<ErrorState error={error} fallbackMessage="Your progress is safe — try again." />)
    expect(screen.getByText('Your progress is safe — try again.')).toBeInTheDocument()
    expect(screen.queryByText('Gateway Timeout')).not.toBeInTheDocument()
    expect(screen.queryByText(/504/)).not.toBeInTheDocument()
  })

  it('falls back to a generic message for a non-ApiError with no fallbackMessage', () => {
    render(<ErrorState error={new Error('boom')} />)
    expect(screen.getByText(/something went wrong/i)).toBeInTheDocument()
  })
})
