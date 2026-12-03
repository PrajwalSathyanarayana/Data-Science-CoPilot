import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { afterEach, describe, expect, it, vi } from 'vitest'

import * as navigate from '@/lib/navigate'
import weatherJson from '@/test/fixtures/weather-report.json'
import { renderAt } from '@/test/render'
import { server } from '@/test/server'

// The sample report pages: open to everyone, the normal report with a strip saying what it is, downloads that
// need no fresh link, and clear messages for a sample that isn't made yet or doesn't exist

const SAMPLE = {
  report_id: 'a'.repeat(32),
  status: 'done',
  step: 'done',
  dataset_name: 'city_energy_daily.csv',
  created_at: '2026-12-02T18:00:00+00:00',
  finished_at: '2026-12-02T18:01:10+00:00',
  error: null,
  expires_at: null,
  // A real report's results, with its column to predict set for the sample
  result: { ...weatherJson, plan: { ...weatherJson.plan, chosen_by: 'you' } },
  downloads: {
    'report.pdf': '/api/examples/city-energy-daily/report.pdf',
    'notebook.ipynb': '/api/examples/city-energy-daily/notebook.ipynb',
  },
}

afterEach(() => vi.restoreAllMocks())

describe('a sample report', () => {
  it('shows the report with the sample strip, open to anyone', async () => {
    let signedIn: string | null = 'not asked'
    server.use(
      http.get('*/api/examples/city-energy-daily', ({ request }) => {
        signedIn = request.headers.get('Authorization')
        return HttpResponse.json(SAMPLE)
      }),
    )
    renderAt('/samples/city-energy-daily')
    expect(await screen.findByRole('heading', { level: 1, name: 'city_energy_daily.csv' })).toBeInTheDocument()
    const strip = screen.getByRole('region', { name: 'About this sample' })
    expect(strip).toHaveTextContent('A sample report on made-up data. It is a real Strata run, shown read-only.')
    expect(within(strip).getByRole('link', { name: 'Analyse your own file' })).toHaveAttribute('href', '/')
    expect(within(strip).getByRole('link', { name: 'Download the data' })).toHaveAttribute(
      'href',
      `${window.location.origin}/api/examples/city-energy-daily/data`, // the server's address; this site when testing
    )
    expect(signedIn).toBeNull()
    expect(document.title).toBe('Sample report: city_energy_daily.csv - Strata')
    // The column to predict was set for the sample, so the page doesn't say a visitor chose it
    expect(screen.getByText(/Predicting/)).not.toHaveTextContent('chosen by you')
    expect(screen.queryByText(/This guest report is deleted/)).not.toBeInTheDocument()
  })

  it('downloads the PDF straight from its lasting link', async () => {
    server.use(http.get('*/api/examples/city-energy-daily', () => HttpResponse.json(SAMPLE)))
    const opened = vi.spyOn(navigate, 'openLink').mockImplementation(() => undefined)
    renderAt('/samples/city-energy-daily')
    const header = (await screen.findByRole('heading', { level: 1 })).closest('header') as HTMLElement
    await userEvent.click(within(header).getByRole('button', { name: /PDF/ }))
    await waitFor(() =>
      expect(opened).toHaveBeenCalledWith(`${window.location.origin}/api/examples/city-energy-daily/report.pdf`),
    )
  })

  it('keeps "chosen by Strata" when Strata picked the column for a sample', async () => {
    const picked = { ...SAMPLE, result: { ...SAMPLE.result, plan: { ...SAMPLE.result.plan, chosen_by: 'strata' } } }
    server.use(http.get('*/api/examples/city-energy-daily', () => HttpResponse.json(picked)))
    renderAt('/samples/city-energy-daily')
    expect(await screen.findByText(/Predicting/)).toHaveTextContent('chosen by Strata')
  })

  it("says so when a sample hasn't been made yet", async () => {
    server.use(
      http.get('*/api/examples/online-orders', () =>
        HttpResponse.json({ detail: 'No sample report with this name.' }, { status: 404 }),
      ),
    )
    renderAt('/samples/online-orders')
    expect(await screen.findByRole('heading', { name: "This sample isn't ready yet" })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to the samples' })).toHaveAttribute('href', '/#samples')
  })

  it("treats an address that isn't one of the four samples as not found, without asking the server", () => {
    renderAt('/samples/not-a-sample')
    expect(screen.getByRole('heading', { name: "There's nothing here" })).toBeInTheDocument()
  })
})
