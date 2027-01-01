import { describe, expect, it } from 'vitest'
import { canSendAgain, classifyStatus, isApiError } from './apiError'

describe('classifyStatus', () => {
  it.each([
    [401, 'unauthorized'],
    [404, 'not_found'],
    [409, 'conflict'],
    [422, 'validation'],
    [429, 'rate_limited'],
    [503, 'unavailable'],
    [504, 'timeout'],
    [418, 'unknown'],
  ] as const)('%i -> %s', (status, kind) => {
    expect(classifyStatus(status)).toBe(kind)
  })

  it('tells a running request from a real conflict, so it can be sent again', () => {
    const error = { kind: classifyStatus(409, 'operation_in_progress'), status: 409, message: '' }
    expect(error.kind).toBe('in_progress')
    expect(canSendAgain(error)).toBe(true)
  })
})

describe('isApiError', () => {
  it('recognizes a well-formed ApiError', () => {
    expect(isApiError({ kind: 'timeout', status: 504, message: 'x' })).toBe(true)
  })

  it('rejects arbitrary objects', () => {
    expect(isApiError(new Error('boom'))).toBe(false)
    expect(isApiError(null)).toBe(false)
    expect(isApiError('string')).toBe(false)
  })
})
