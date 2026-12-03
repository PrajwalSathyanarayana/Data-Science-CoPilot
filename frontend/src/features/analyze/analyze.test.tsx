import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it, vi } from 'vitest'

import type { FilePreview } from '@/api/schemas'
import { settingsFrom } from '@/features/analyze/settings'
import type { Auth } from '@/features/auth/context'
import { loadPreview, savePreview } from '@/features/upload/previewStore'
import { OPEN_MODE, renderAt } from '@/test/render'
import { server, WEATHER_PREVIEW } from '@/test/server'

const REPORT_ID = 'a'.repeat(32)

// A stand-in for Cloudflare's widget: a button that hands over the next token, and a record of resets
const turnstile = vi.hoisted(() => ({ resets: 0, next: 1 }))
vi.mock('@marsidev/react-turnstile', async () => {
  const { forwardRef, useImperativeHandle } = await import('react')
  return {
    Turnstile: forwardRef<{ reset: () => void }, { onSuccess: (token: string) => void }>(function Turnstile(
      { onSuccess },
      ref,
    ) {
      useImperativeHandle(ref, () => ({ reset: () => void (turnstile.resets += 1) }))
      return (
        <button type="button" onClick={() => onSuccess(`token-${turnstile.next++}`)}>
          Pass the bot check
        </button>
      )
    }),
  }
})

// A file whose dates and units are unclear: the real questions from the file check
const ORDERS_PREVIEW: FilePreview = {
  ...WEATHER_PREVIEW,
  dataset_name: 'orders.csv',
  rows: 60,
  columns: 3,
  questions: [
    {
      kind: 'date_order',
      columns: ['order_date'],
      prompt:
        "Every day in order_date is 12 or less, so the order can't be told from the data. Is 01/01/2026 day/month or month/day?",
      example: '01/01/2026',
      setting: 'date_dayfirst',
      options: ['day_first', 'month_first'],
    },
    {
      kind: 'unit',
      columns: ['weight'],
      prompt: 'weight is written in several units (g, kg). Which one should the report use?',
      example: null,
      setting: 'units.weight',
      options: ['g', 'kg'],
    },
  ],
}

function guest(token = 'guest-token'): Auth & { getToken: ReturnType<typeof vi.fn> } {
  return { enabled: true, ready: true, viewer: 'none', getToken: vi.fn(async () => token) }
}

// Records what the page sent to POST /api/analyze
function acceptAnalysis() {
  const sent: { form?: FormData; auth?: string | null } = {}
  server.use(
    http.post('*/api/analyze', async ({ request }) => {
      sent.form = await request.formData()
      sent.auth = request.headers.get('authorization')
      return HttpResponse.json(
        { report_id: REPORT_ID, status: 'queued', status_url: `/api/status/${REPORT_ID}` },
        { status: 202 },
      )
    }),
  )
  return sent
}

describe('turning answers into settings', () => {
  it('sends only what was chosen', () => {
    expect(settingsFrom('', {}, 3, 3)).toEqual({ hypothesis_count: 3, model_rec_count: 3 })
    expect(settingsFrom('storm_warning', { date_dayfirst: 'month_first', 'units.weight': 'kg' }, 7, 5)).toEqual({
      target_column: 'storm_warning',
      hypothesis_count: 7,
      model_rec_count: 5,
      date_dayfirst: false,
      units: { weight: 'kg' },
    })
  })
})

describe('the setup page', () => {
  it('asks for a file when none has been checked', () => {
    renderAt('/analyze')
    expect(screen.getByRole('heading', { name: 'Choose a file first' })).toBeInTheDocument()
  })

  it("shows the file and every column's verdict, with blocked columns not choosable", () => {
    savePreview(WEATHER_PREVIEW)
    renderAt('/analyze')
    expect(screen.getByRole('heading', { name: 'weather_ddmm.csv' })).toBeInTheDocument()
    expect(screen.getByText('340 rows · 5 columns')).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: /Let Strata suggest one/ })).toBeChecked()
    expect(screen.getByRole('radio', { name: /observed_on/ })).toBeDisabled()
    expect(
      screen.getByText('None. The dates and units in this file are clear, so there is nothing to answer.'),
    ).toBeInTheDocument()
  })

  it('starts the analysis with the chosen settings and opens its progress page', async () => {
    savePreview(WEATHER_PREVIEW)
    const sent = acceptAnalysis()
    const { router } = renderAt('/analyze')
    await userEvent.click(screen.getByRole('radio', { name: /station/ }))
    await userEvent.click(screen.getByRole('button', { name: 'More hypotheses' }))
    await userEvent.click(screen.getByRole('button', { name: 'Analyse' }))
    await vi.waitFor(() => expect(router.state.location.pathname).toBe(`/reports/${REPORT_ID}`))
    expect(sent.form?.get('preview_id')).toBe(WEATHER_PREVIEW.preview_id)
    expect(JSON.parse(String(sent.form?.get('config')))).toEqual({
      target_column: 'station',
      hypothesis_count: 4,
      model_rec_count: 3,
    })
    expect(sent.auth).toBeNull() // open mode: no sign-in
    expect(loadPreview()).toBeNull() // the file is in the analysis now
  })

  it('needs the questions answered before it can start', async () => {
    savePreview(ORDERS_PREVIEW)
    const sent = acceptAnalysis()
    renderAt('/analyze')
    const analyse = screen.getByRole('button', { name: 'Analyse' })
    expect(analyse).toBeDisabled()
    expect(screen.getByText('Answer the questions above to continue.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Day/month (31/12)' }))
    await userEvent.click(screen.getByRole('button', { name: 'kg' }))
    expect(analyse).toBeEnabled()
    await userEvent.click(analyse)
    await vi.waitFor(() => expect(sent.form).toBeDefined())
    expect(JSON.parse(String(sent.form?.get('config')))).toMatchObject({ date_dayfirst: true, units: { weight: 'kg' } })
  })

  it('makes a visitor a guest when they start, and sends the guest token', async () => {
    savePreview(WEATHER_PREVIEW)
    const sent = acceptAnalysis()
    const auth = guest()
    renderAt('/analyze', auth)
    expect(
      screen.getByText('This uses your free guest report. Sign up for 2 a day and 10 a month.'),
    ).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Analyse' }))
    await vi.waitFor(() => expect(sent.auth).toBe('Bearer guest-token'))
    expect(auth.getToken).toHaveBeenCalledWith({ becomeGuest: true })
  })

  it('waits for the bot check before starting a guest, and asks for a fresh token after a failed try', async () => {
    vi.stubEnv('VITE_TURNSTILE_SITE_KEY', 'test-site-key')
    turnstile.resets = 0
    savePreview(WEATHER_PREVIEW)
    server.use(http.post('*/api/analyze', () => HttpResponse.json({ detail: 'Busy' }, { status: 503 })))
    const auth = guest()
    renderAt('/analyze', auth)
    expect(screen.getByRole('button', { name: 'Checking your browser...' })).toBeDisabled()

    await userEvent.click(screen.getByRole('button', { name: 'Pass the bot check' }))
    await userEvent.click(screen.getByRole('button', { name: 'Analyse' }))
    await vi.waitFor(() => expect(turnstile.resets).toBe(1))
    expect(auth.getToken).toHaveBeenCalledWith({ becomeGuest: true, captchaToken: 'token-1' })
    // The spent token is dropped, so the button waits for a new one
    expect(screen.getByRole('button', { name: 'Checking your browser...' })).toBeDisabled()
    vi.unstubAllEnvs()
  })

  it('shows a limit with its next step instead of the button', async () => {
    savePreview(WEATHER_PREVIEW)
    server.use(
      http.post('*/api/analyze', () =>
        HttpResponse.json(
          {
            detail: {
              message: "You've used your free report. Sign up for 2 reports a day and 10 a month.",
              reason: 'guest_used',
              resets_on: null,
            },
          },
          { status: 429 },
        ),
      ),
    )
    renderAt('/analyze', guest())
    await userEvent.click(screen.getByRole('button', { name: 'Analyse' }))
    expect(await screen.findByText('Your free report is used')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Sign up' })).toHaveAttribute('href', '/signin?mode=signup')
    expect(screen.queryByRole('button', { name: 'Analyse' })).not.toBeInTheDocument()
  })

  it('offers to choose the file again when the checked file has expired', async () => {
    savePreview(WEATHER_PREVIEW)
    server.use(
      http.post('*/api/analyze', () =>
        HttpResponse.json(
          { detail: "This chosen file has expired or doesn't exist. Please choose the file again." },
          { status: 404 },
        ),
      ),
    )
    renderAt('/analyze')
    await userEvent.click(screen.getByRole('button', { name: 'Analyse' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('This chosen file has expired')
    expect(screen.getByRole('link', { name: 'Choose the file again' })).toHaveAttribute('href', '/')
  })

  it("tells a signed-in person what's left, and shows a used-up day before they start", async () => {
    savePreview(WEATHER_PREVIEW)
    const account: Auth = { ...OPEN_MODE, enabled: true, viewer: 'account', getToken: async () => 'priya-token' }
    server.use(
      http.get('*/api/me/usage', () =>
        HttpResponse.json({
          can_start: false,
          message: "You've used today's 2 reports. You can start another tomorrow (the count resets at midnight UTC).",
          reason: 'daily',
          reports_left_today: 0,
          reports_left_this_month: 8,
          is_guest: false,
        }),
      ),
    )
    renderAt('/analyze', account)
    const notice = (await screen.findByText(/You've used today's 2 reports/)).closest('[role="status"]') as HTMLElement
    expect(within(notice).getByText("Today's reports are used")).toBeInTheDocument()
    expect(within(notice).getByRole('link', { name: 'My reports' })).toHaveAttribute('href', '/reports')
    expect(screen.queryByRole('button', { name: 'Analyse' })).not.toBeInTheDocument()
  })
})

describe('the top bar and sign-in state', () => {
  it.each([
    ['none', 'link', 'Sign in'],
    ['guest', 'link', 'Sign up'],
    ['account', 'button', 'Account'], // opens the menu with the settings and Sign out
  ] as const)('%s sees %s %s', (viewer, role, name) => {
    renderAt('/', { ...OPEN_MODE, enabled: true, viewer })
    expect(screen.getByRole(role, { name })).toBeInTheDocument()
  })
})
