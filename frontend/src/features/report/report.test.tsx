import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { drawn, firePlotEvent } from '@/test/fakePlotly'
import shopJson from '@/test/fixtures/shop-report.json'
import weatherJson from '@/test/fixtures/weather-report.json'
import { renderAt } from '@/test/render'
import { server } from '@/test/server'

vi.mock('@/lib/navigate', () => ({ openLink: vi.fn() }))
const { openLink } = await import('@/lib/navigate')

// The report page: progress while the analysis runs, then the report on the same address

const ID = '0123456789abcdef0123456789abcdef'
const PATH = `/reports/${ID}`
const LINKS = {
  'report.pdf': '/api/download/x/report.pdf?sig=1',
  'notebook.ipynb': '/api/download/x/notebook.ipynb?sig=1',
}

function answer(body: Record<string, unknown>) {
  return { report_id: ID, dataset_name: 'weather_ddmm.csv', created_at: new Date().toISOString(), ...body }
}

function serve(...bodies: Record<string, unknown>[]) {
  let call = 0
  server.use(
    http.get(`*/api/status/${ID}`, () => {
      const body = bodies[Math.min(call, bodies.length - 1)]!
      call += 1
      return HttpResponse.json(answer(body))
    }),
  )
  return () => call
}

const done = (result: unknown = weatherJson, extra: Record<string, unknown> = {}) => ({
  status: 'done',
  step: 'done',
  result,
  downloads: LINKS,
  ...extra,
})

afterEach(() => vi.mocked(openLink).mockClear())

describe('while the analysis runs', () => {
  it('shows the step, the steps before it as done, and the time so far', async () => {
    serve({ status: 'running', step: 'drawing the charts', created_at: new Date(Date.now() - 75_000).toISOString() })
    renderAt(PATH)
    expect(await screen.findByRole('heading', { name: 'Analysing weather_ddmm.csv' })).toBeInTheDocument()
    expect(screen.getByText('Now: drawing the charts')).toBeInTheDocument()
    expect(screen.getByText(/^1 min 1\d s so far/)).toBeInTheDocument()
    const steps = within(screen.getByRole('list')).getAllByRole('listitem')
    expect(steps).toHaveLength(12)
    expect(steps[4]).toHaveTextContent('Running the analysis tools(done)')
    expect(steps[5]).toHaveTextContent('Drawing the charts(in progress)')
    expect(steps[6]).not.toHaveTextContent('(')
  })

  it('asks again and shows the report once it is ready, on the same address', async () => {
    const calls = serve({ status: 'running', step: 'writing insights' }, done())
    renderAt(PATH)
    expect(await screen.findByText('Now: writing insights')).toBeInTheDocument()
    expect(await screen.findByRole('heading', { name: 'Insights' }, { timeout: 5000 })).toBeInTheDocument()
    expect(calls()).toBeGreaterThanOrEqual(2)
  })
})

describe('when the analysis stopped', () => {
  it("says so, and that a failure on our side doesn't count", async () => {
    serve({
      status: 'failed',
      step: 'failed',
      error: 'The analysis was interrupted because the server restarted. Please upload the file again.',
      counts_toward_limit: false,
    })
    renderAt(PATH)
    expect(await screen.findByRole('heading', { name: "The analysis didn't finish" })).toBeInTheDocument()
    expect(screen.getByText(/server restarted/)).toBeInTheDocument()
    expect(screen.getByText(/doesn't count against your limit/)).toBeInTheDocument()
  })

  it('a problem in the file counts as a report', async () => {
    serve({ status: 'failed', step: 'failed', error: 'The file has no data rows.', counts_toward_limit: true })
    renderAt(PATH)
    expect(await screen.findByText('This counts as a report, because the problem was in the file.')).toBeInTheDocument()
  })

  it("a report that isn't there (deleted, expired, someone else's) gets one plain answer", async () => {
    server.use(
      http.get(`*/api/status/${ID}`, () => HttpResponse.json({ detail: 'No report with this ID.' }, { status: 404 })),
    )
    renderAt(PATH)
    expect(await screen.findByRole('heading', { name: "This report isn't here" })).toBeInTheDocument()
  })
})

describe('a finished report', () => {
  it('shows what was predicted, what stood out, and the key findings open with their charts', async () => {
    serve(done())
    renderAt(PATH)
    expect(await screen.findByRole('heading', { level: 1, name: 'weather_ddmm.csv' })).toBeInTheDocument()
    expect(screen.getByText(/340 rows · 5 columns/)).toBeInTheDocument()
    expect(screen.getByText(/Predicting/)).toHaveTextContent('Predicting storm_warning (a category), chosen by Strata')
    expect(screen.getByRole('heading', { name: 'Spotted in your data' })).toBeInTheDocument()
    expect(screen.getByText('Rare outcome')).toBeInTheDocument()

    // 3 key findings start open, so their 5 charts are drawn; the other 3 insights wait to be opened
    await waitFor(() => expect(drawn).toHaveLength(5))
    expect(screen.getAllByText('Hide the details')).toHaveLength(3)
    expect(screen.getByRole('figure', { name: /Class balance of storm_warning/ })).toBeInTheDocument()
  })

  it('opens an insight with its charts, and links back to a chart shown earlier', async () => {
    serve(done())
    const user = userEvent.setup()
    renderAt(PATH)
    await screen.findByText('Show the details and chart', { selector: '#insight-4 span' })
    await user.click(screen.getByText('Show the details and chart', { selector: '#insight-4 span' }))
    const insight = document.getElementById('insight-4')!
    // time_2 was already shown with insight 1, so insight 4 draws only time_1 and points back
    expect(within(insight).getByRole('figure', { name: /Rows per week/ })).toBeInTheDocument()
    expect(within(insight).getByRole('link', { name: /with insight 1/ })).toBeInTheDocument()
  })

  it('filters insights by key findings and by kind', async () => {
    serve(done())
    const user = userEvent.setup()
    renderAt(PATH)
    const filters = await screen.findByRole('group', { name: 'Filter insights' })
    expect(within(filters).getByRole('button', { name: 'All (6)' })).toHaveAttribute('aria-pressed', 'true')
    await user.click(within(filters).getByRole('button', { name: 'Relationships (2)' }))
    expect(document.querySelectorAll('details[id^="insight-"]')).toHaveLength(2)
    await user.click(within(filters).getByRole('button', { name: 'Key findings (3)' }))
    expect(document.querySelectorAll('details[id^="insight-"]')).toHaveLength(3)
  })

  it('shows the numbers behind a chart as a table', async () => {
    serve(done())
    const user = userEvent.setup()
    renderAt(PATH)
    const figure = await screen.findByRole('figure', { name: /Class balance of storm_warning/ })
    await user.click(within(figure).getByRole('button', { name: 'Show the numbers' }))
    const table = within(figure).getByRole('table')
    expect(within(table).getByRole('rowheader', { name: 'no' })).toBeInTheDocument()
    expect(within(table).getByRole('cell', { name: '326' })).toBeInTheDocument()
  })

  it('saves a chart as an image with a solid background and its title', async () => {
    serve(done())
    const user = userEvent.setup()
    renderAt(PATH)
    const figure = await screen.findByRole('figure', { name: /Class balance of storm_warning/ })
    await user.click(within(figure).getByRole('button', { name: /^Save image: / }))
    const { saved } = await import('@/test/fakePlotly')
    await waitFor(() => expect(saved).toHaveLength(1))
    expect(saved[0]!.figure).toMatchObject({ layout: { title: { text: 'Class balance of storm_warning' } } })
    expect((saved[0]!.figure as { layout: { paper_bgcolor: string } }).layout.paper_bgcolor).not.toBe('rgba(0,0,0,0)')
  })

  it('names the section of charts no insight uses and says what they are', async () => {
    serve(done(shopJson))
    renderAt(PATH)
    const title = await screen.findByText('More about your data', { selector: 'summary span' })
    expect(title.closest('summary')).toHaveTextContent(
      "Charts of the columns and pairs that no insight above uses. They show the data's shape; nothing in them stood out enough for an insight.",
    )
    expect(screen.getByRole('link', { name: 'More about your data' })).toHaveAttribute('href', '#charts')
  })

  it('a heatmap square opens the chart for that pair, even inside a closed insight', async () => {
    serve(done(shopJson))
    const user = userEvent.setup()
    renderAt(PATH)
    // In the shop report the heatmap is under More about your data, and the order value / CAD chart is in closed insight 5
    await user.click(await screen.findByText('Show them'))
    const heat = await screen.findByRole('figure', { name: /Correlation between number columns/ })
    expect(document.getElementById('insight-5')).not.toHaveAttribute('open')
    const plot = within(heat).getByRole('img')
    await waitFor(() => expect(drawn.some((d) => d.el === plot)).toBe(true))
    firePlotEvent(plot, 'plotly_click', { points: [{ pointNumber: [0, 1] }] })
    const insight = document.getElementById('insight-5')!
    expect(
      await within(insight).findByRole('figure', { name: /Order value \(CAD\) vs order value/ }),
    ).toBeInTheDocument()
    expect(insight).toHaveAttribute('open')
  })

  it('shows hypotheses and models with how many were asked for', async () => {
    const result = structuredClone(weatherJson) as Record<string, any>
    result.suggestions.hypotheses_asked = 5
    result.suggestions.models_asked = 3
    serve(done(result))
    renderAt(PATH)
    expect(await screen.findByText(/3 of the up to 5 hypotheses you asked for\./)).toBeInTheDocument()
    expect(screen.getByText(/3 of the up to 3 models you asked for\./)).toBeInTheDocument()
    expect(screen.getByText('Ready, with cautions')).toBeInTheDocument()
    expect(screen.getByText('Start here')).toBeInTheDocument()
  })

  it('downloads with a fresh link each time', async () => {
    const calls = serve(done())
    const user = userEvent.setup()
    renderAt(PATH)
    await user.click(await screen.findByRole('button', { name: 'Download PDF' }))
    await waitFor(() => expect(openLink).toHaveBeenCalledWith(`${window.location.origin}${LINKS['report.pdf']}`))
    expect(calls()).toBe(2) // asked again for links that work for the next hour
    expect(screen.getByRole('status')).toHaveTextContent('Downloading report.pdf')
  })

  it("says when a download isn't available", async () => {
    serve(done(weatherJson, { downloads: { 'notebook.ipynb': LINKS['notebook.ipynb'] } }))
    const user = userEvent.setup()
    renderAt(PATH)
    await user.click(await screen.findByRole('button', { name: 'Download PDF' }))
    expect(await screen.findByText("report.pdf isn't available for this report.")).toBeInTheDocument()
    expect(openLink).not.toHaveBeenCalled()
  })

  it("a guest's report counts down to when it is deleted, and offers to keep it", async () => {
    const expires = new Date(Date.now() + ((6 * 24 + 21) * 60 + 14) * 60_000 + 30_000).toISOString()
    serve(done(weatherJson, { expires_at: expires }))
    renderAt(PATH)
    expect(await screen.findByText(/deleted in 6 days, 21 hours and 14 minutes/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Sign up to keep it' })).toHaveAttribute('href', '/signin?mode=signup')
  })

  it('an account holder sees no countdown', async () => {
    serve(done())
    renderAt(PATH)
    await screen.findByRole('heading', { level: 1, name: 'weather_ddmm.csv' })
    expect(screen.queryByText(/This guest report is deleted/)).not.toBeInTheDocument()
  })

  it('has the chat coming in 2.0, which cannot be used yet', async () => {
    serve(done())
    const user = userEvent.setup()
    renderAt(PATH)
    await user.click(await screen.findByRole('button', { name: 'Chat with your report (coming soon)' }))
    const panel = screen.getByRole('dialog', { name: 'Chat with your report' })
    expect(within(panel).getByText('Coming in Strata 2.0')).toBeInTheDocument()
    expect(within(panel).getByRole('textbox')).toBeDisabled()
  })

  it('a report with only measured findings lists them, with every chart under Charts', async () => {
    const result = {
      ...weatherJson,
      findings_kind: 'findings',
      insights: [],
      findings: [
        { category: 'data_quality', category_label: 'Data quality', text: 'No missing values in any column.' },
      ],
    }
    serve(done(result))
    renderAt(PATH)
    expect(await screen.findByRole('heading', { name: 'Findings' })).toBeInTheDocument()
    expect(screen.getByText('No missing values in any column.')).toBeInTheDocument()
    await waitFor(() => expect(drawn).toHaveLength(weatherJson.charts.length))
  })
})
