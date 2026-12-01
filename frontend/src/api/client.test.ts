import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { z } from 'zod'

import { server } from '@/test/server'

import { ApiError, apiFetch, errorFrom, NETWORK_PROBLEM } from './client'

describe('errors from the API', () => {
  it('keeps a plain message as it is', () => {
    const error = errorFrom(400, { detail: 'The file is empty.' })
    expect([error.status, error.message, error.reason]).toEqual([400, 'The file is empty.', null])
  })

  it('reads a limit with its reason and reset date', () => {
    const error = errorFrom(429, {
      detail: { message: "You've used today's 2 reports.", reason: 'daily', resets_on: '2026-12-02' },
    })
    expect([error.message, error.reason, error.resetsOn]).toEqual([
      "You've used today's 2 reports.",
      'daily',
      '2026-12-02',
    ])
  })

  it('never shows a raw body it does not understand', () => {
    expect(errorFrom(500, '<html>Bad gateway</html>').message).toMatch(/on our side/)
  })
})

describe('apiFetch', () => {
  const Thing = z.object({ name: z.string() })

  it('returns an answer that matches its schema', async () => {
    server.use(http.get('*/api/thing', () => HttpResponse.json({ name: 'ok' })))
    await expect(apiFetch('/api/thing', Thing)).resolves.toEqual({ name: 'ok' })
  })

  it('refuses an answer that does not match, instead of showing half-checked data', async () => {
    server.use(http.get('*/api/thing', () => HttpResponse.json({ nom: 'ok' })))
    await expect(apiFetch('/api/thing', Thing)).rejects.toThrow(/on our side/)
  })

  it('turns a failed connection into a message a person can act on', async () => {
    server.use(http.get('*/api/thing', () => HttpResponse.error()))
    const error = await apiFetch('/api/thing', Thing).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).message).toBe(NETWORK_PROBLEM)
  })
})
