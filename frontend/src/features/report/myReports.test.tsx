import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'

import type { Auth } from '@/features/auth/context'
import { renderAt } from '@/test/render'
import { server } from '@/test/server'

// My reports: the list, opening one, deleting one, and what someone without a list sees

const ACCOUNT: Auth = { enabled: true, ready: true, viewer: 'account', getToken: async () => 'priya-token' }
const GUEST: Auth = { enabled: true, ready: true, viewer: 'guest', getToken: async () => 'guest-token' }

const DONE = {
  report_id: 'b'.repeat(32),
  dataset_name: 'weather_ddmm.csv',
  status: 'done',
  step: 'done',
  created_at: '2026-11-29T15:02:00Z',
  finished_at: '2026-11-29T15:02:58Z',
  expires_at: null,
}
const RUNNING = {
  ...DONE,
  report_id: 'a'.repeat(32),
  dataset_name: 'shop_orders.csv',
  status: 'running',
  step: 'drawing the charts',
  finished_at: null,
}

function serveList(reports: object[]) {
  const seen: string[] = []
  server.use(
    http.get('*/api/me/reports', ({ request }) => {
      seen.push(request.headers.get('Authorization') ?? '')
      return HttpResponse.json({ reports, as_of: '2026-11-30T00:00:00Z' })
    }),
  )
  return seen
}

describe('the list', () => {
  it('shows each report newest first, with its progress, and opens it', async () => {
    const seen = serveList([RUNNING, DONE])
    renderAt('/reports', ACCOUNT)
    const items = await screen.findAllByRole('listitem')
    expect(items).toHaveLength(2)
    expect(items[0]).toHaveTextContent('shop_orders.csv')
    expect(items[0]).toHaveTextContent('drawing the charts')
    expect(within(items[0]!).getByText('Running')).toBeInTheDocument()
    expect(items[1]).toHaveTextContent('finished in 58 s')
    expect(within(items[1]!).getByRole('link', { name: 'weather_ddmm.csv' })).toHaveAttribute(
      'href',
      `/reports/${DONE.report_id}`,
    )
    expect(seen[0]).toBe('Bearer priya-token')
  })

  it("a running report can't be deleted yet", async () => {
    serveList([RUNNING, DONE])
    renderAt('/reports', ACCOUNT)
    expect(await screen.findByRole('button', { name: 'Delete shop_orders.csv' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Delete weather_ddmm.csv' })).toBeEnabled()
  })

  it("a guest's report says when it is deleted", async () => {
    const expires = new Date(Date.now() + ((6 * 24 + 21) * 60 + 5) * 60_000).toISOString()
    serveList([{ ...DONE, expires_at: expires }])
    renderAt('/reports', GUEST)
    expect(await screen.findByText('Deleted in 6 days 21 hours unless you sign up')).toBeInTheDocument()
    expect(screen.getByText(/Your guest report/)).toBeInTheDocument()
  })

  it('an empty list invites a first report', async () => {
    serveList([])
    renderAt('/reports', ACCOUNT)
    expect(await screen.findByText('No reports yet. Upload a file to make your first one.')).toBeInTheDocument()
  })

  it('shows placeholders while the list loads', async () => {
    server.use(http.get('*/api/me/reports', () => new Promise(() => {})))
    renderAt('/reports', ACCOUNT)
    expect(await screen.findByLabelText('Loading your reports')).toBeInTheDocument()
  })
})

describe('deleting', () => {
  it('asks first, then deletes, says so, and the list no longer has it', async () => {
    let reports: object[] = [DONE]
    const deleted: string[] = []
    server.use(
      http.get('*/api/me/reports', () => HttpResponse.json({ reports, as_of: '2026-11-30T00:00:00Z' })),
      http.delete('*/api/me/reports/:id', ({ params }) => {
        deleted.push(String(params.id))
        reports = []
        return new HttpResponse(null, { status: 204 })
      }),
    )
    const user = userEvent.setup()
    renderAt('/reports', ACCOUNT)
    await user.click(await screen.findByRole('button', { name: 'Delete weather_ddmm.csv' }))
    const dialog = screen.getByRole('dialog', { name: 'Delete weather_ddmm.csv?' })
    expect(within(dialog).getByText(/still counts towards today's and this month's reports/)).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Delete report' }))
    expect(await screen.findByRole('status')).toHaveTextContent('weather_ddmm.csv deleted')
    expect(deleted).toEqual([DONE.report_id])
    await waitFor(() => expect(screen.getByText(/No reports yet/)).toBeInTheDocument())
  })

  it('Cancel keeps the report', async () => {
    serveList([DONE])
    const user = userEvent.setup()
    renderAt('/reports', ACCOUNT)
    await user.click(await screen.findByRole('button', { name: 'Delete weather_ddmm.csv' }))
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'weather_ddmm.csv' })).toBeInTheDocument()
  })

  it("passes on the server's reason when it can't delete", async () => {
    serveList([DONE])
    server.use(
      http.delete('*/api/me/reports/:id', () =>
        HttpResponse.json({ detail: 'This report is still running. Delete it once it has finished.' }, { status: 409 }),
      ),
    )
    const user = userEvent.setup()
    renderAt('/reports', ACCOUNT)
    await user.click(await screen.findByRole('button', { name: 'Delete weather_ddmm.csv' }))
    await user.click(screen.getByRole('button', { name: 'Delete report' }))
    expect(await screen.findByRole('status')).toHaveTextContent('This report is still running')
  })
})

describe('without a list', () => {
  it('someone not signed in is asked to sign in, and nothing is requested', async () => {
    const seen = serveList([DONE])
    renderAt('/reports', { ...ACCOUNT, viewer: 'none', getToken: async () => null })
    expect(await screen.findByRole('heading', { name: 'Sign in to see your reports' })).toBeInTheDocument()
    expect(seen).toEqual([])
  })

  it('open mode (no accounts on this server) says why there is no list', async () => {
    renderAt('/reports')
    expect(await screen.findByRole('heading', { name: "Accounts aren't set up here" })).toBeInTheDocument()
  })
})
