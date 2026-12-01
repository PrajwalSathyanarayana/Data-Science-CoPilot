import * as Dialog from '@radix-ui/react-dialog'
import { useEffect, useMemo, useRef, useState } from 'react'

import type { Chart } from '@/api/report'
import { useMediaQuery } from '@/lib/media'
import { useTheme } from '@/lib/theme'

import {
  describe,
  dimmedOpacity,
  hasFlaggedRows,
  hasManyBars,
  numbersTable,
  pairChartFor,
  styledFigure,
  type ChartColours,
  type ChartOptions,
  type Figure,
} from './charts'
import { loadPlotly, type PlotElement, type PlotEvent } from './plotly'

// One chart from the report, with what every chart offers (values on hover, full screen, the numbers as a table,
// save as image) and the switches its kind allows (sort and turn long bar charts, hide flagged outliers, jump from
// a heatmap cell to that pair's chart).

function colours(_theme: string): ChartColours {
  const css = getComputedStyle(document.documentElement)
  const read = (name: string, fallback: string) => css.getPropertyValue(name).trim() || fallback
  return {
    text: read('--text-2', '#cbd5e1'),
    muted: read('--muted', '#a7afbc'),
    grid: read('--line', '#262c36'),
    surface: read('--surface', '#161a21'),
    series: ['--band-3', '--band-5', '--band-1', '--band-4', '--band-2'].map((n) => read(n, '#38bdf8')),
  }
}

interface PlotProps {
  chart: Chart
  figure: Figure
  height: number
  compact: boolean
  onCell?: (row: number, column: number) => void
}

function Plot({ chart, figure, height, compact, onCell }: PlotProps) {
  const ref = useRef<PlotElement>(null)
  const [failed, setFailed] = useState(false)
  const dims = chart.kind === 'bar' || chart.kind === 'histogram'

  useEffect(() => {
    const el = ref.current
    if (!el) return
    let gone = false
    loadPlotly()
      .then(async (plotly) => {
        if (gone) return
        await plotly.react(
          el,
          figure.data,
          { ...figure.layout, height },
          {
            displayModeBar: false,
            responsive: true,
            scrollZoom: false,
            doubleClick: compact ? false : 'reset',
          },
        )
        el.removeAllListeners?.('plotly_hover')
        el.removeAllListeners?.('plotly_unhover')
        el.removeAllListeners?.('plotly_click')
        if (dims) {
          el.on?.('plotly_hover', (event: PlotEvent) => {
            const point = event.points?.[0]
            if (point?.curveNumber === undefined || typeof point.pointNumber !== 'number') return
            const count = (figure.data[point.curveNumber]?.x as unknown[] | undefined)?.length ?? 0
            void plotly.restyle(el, { 'marker.opacity': [dimmedOpacity(count, point.pointNumber)] }, [
              point.curveNumber,
            ])
          })
          el.on?.('plotly_unhover', () => {
            void plotly.restyle(el, { 'marker.opacity': 1 })
          })
        }
        if (onCell) {
          el.on?.('plotly_click', (event: PlotEvent) => {
            const cell = event.points?.[0]?.pointNumber
            if (Array.isArray(cell) && cell.length === 2) onCell(cell[0]!, cell[1]!)
          })
        }
      })
      .catch(() => {
        if (!gone) setFailed(true)
      })
    return () => {
      gone = true
    }
  }, [figure, height, compact, dims, onCell])

  // The chart's drawing is let go when the chart leaves the page
  useEffect(() => {
    const el = ref.current
    return () => {
      if (el) void loadPlotly().then((plotly) => plotly.purge(el))
    }
  }, [])

  if (failed) {
    return <p className="m-0 text-sm text-muted">This chart couldn't be drawn. Its numbers are below.</p>
  }
  return <div ref={ref} role="img" aria-label={describe(chart)} style={{ height }} className="w-full" />
}

function NumbersView({ chart }: { chart: Chart }) {
  const table = useMemo(() => numbersTable(chart), [chart])
  return (
    <div className="max-h-80 overflow-auto rounded-[10px] border border-line">
      <table className="w-full border-collapse text-left text-[13px] tabular-nums">
        <caption className="sr-only">The numbers behind {chart.title}</caption>
        <thead className="sticky top-0 bg-raised">
          <tr>
            {table.headers.map((h, n) => (
              <th key={n} scope="col" className="px-3 py-2 font-semibold">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((row, r) => (
            <tr key={r} className="border-t border-line">
              {row.map((cell, c) =>
                c === 0 ? (
                  <th key={c} scope="row" className="px-3 py-1.5 font-medium">
                    {cell}
                  </th>
                ) : (
                  <td key={c} className="px-3 py-1.5 text-text-2">
                    {cell}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Toggle({ on, onClick, children }: { on: boolean; onClick: () => void; children: string }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onClick}
      className={`min-h-9 rounded-full border px-3 text-[13px] font-medium ${
        on ? 'border-primary bg-good-bg text-text' : 'border-line-strong text-text-2'
      }`}
    >
      {children}
    </button>
  )
}

function Action({ onClick, children, label }: { onClick: () => void; children: string; label?: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      className="min-h-9 rounded-[8px] px-2.5 text-[13px] font-medium text-link hover:bg-raised"
    >
      {children}
    </button>
  )
}

interface Props {
  chart: Chart
  charts: Chart[] // the whole report's, so a heatmap cell can find its pair's chart
  onJump?: (chartId: string) => void
}

export function ChartView({ chart, charts, onJump }: Props) {
  const theme = useTheme()
  const compact = useMediaQuery('(max-width: 640px)')
  const [options, setOptions] = useState<ChartOptions>({ showFlagged: true })
  const [showNumbers, setShowNumbers] = useState(false)
  const [message, setMessage] = useState('')

  // The colours are read again when the theme changes
  const palette = useMemo(() => colours(theme), [theme])
  const figure = useMemo(
    () => styledFigure(chart, palette, { ...options, compact }),
    [chart, palette, options, compact],
  )
  const manyBars = hasManyBars(chart)
  const jumps = chart.kind === 'heatmap' && onJump !== undefined
  const onCell = useMemo(() => {
    if (!jumps) return undefined
    return (row: number, column: number) => {
      const pair = pairChartFor(chart, row, column, charts)
      if (pair) onJump(pair.id)
      else setMessage('This pair has no chart of its own in this report.')
    }
  }, [jumps, chart, charts, onJump])

  async function saveImage() {
    const plotly = await loadPlotly()
    const picture = styledFigure(chart, palette, { ...options, forImage: true })
    await plotly.downloadImage(
      { data: picture.data, layout: { ...picture.layout, title: { text: chart.title } } },
      { format: 'png', filename: chart.id, width: 1200, height: 700 },
    )
  }

  const switches = (
    <>
      {manyBars && (
        <>
          <Toggle on={!!options.sorted} onClick={() => setOptions((o) => ({ ...o, sorted: !o.sorted }))}>
            Biggest first
          </Toggle>
          <Toggle on={!!options.horizontal} onClick={() => setOptions((o) => ({ ...o, horizontal: !o.horizontal }))}>
            Bars on their side
          </Toggle>
        </>
      )}
      {hasFlaggedRows(chart) && (
        <Toggle
          on={options.showFlagged !== false}
          onClick={() => setOptions((o) => ({ ...o, showFlagged: o.showFlagged === false }))}
        >
          Show flagged outliers
        </Toggle>
      )}
    </>
  )

  return (
    <figure
      id={`chart-${chart.id}`}
      aria-labelledby={`chart-title-${chart.id}`}
      className="m-0 flex scroll-mt-20 flex-col gap-2.5 rounded-xl border border-line bg-surface-2 p-3.5"
    >
      <figcaption className="flex flex-col gap-1">
        <span id={`chart-title-${chart.id}`} className="text-[15px] font-semibold">
          {chart.title}
        </span>
        <span className="text-[13px] text-muted">{chart.caption}</span>
        {chart.sampled && (
          <span className="text-[13px] text-faint">
            Showing a random {chart.sampled.shown.toLocaleString()} of {chart.sampled.of.toLocaleString()} rows, so the
            chart stays quick.
          </span>
        )}
        {jumps && <span className="text-[13px] text-faint">Select a square to open the chart for that pair.</span>}
      </figcaption>

      <Plot chart={chart} figure={figure} height={compact ? 260 : 300} compact={compact} onCell={onCell} />
      {message && (
        <p role="status" className="m-0 text-[13px] text-muted">
          {message}
        </p>
      )}

      <div className="flex flex-wrap items-center gap-1.5">
        {switches}
        <span className="flex-1" />
        <Action onClick={() => setShowNumbers((s) => !s)}>
          {showNumbers ? 'Hide the numbers' : 'Show the numbers'}
        </Action>
        <Dialog.Root>
          <Dialog.Trigger asChild>
            <button
              type="button"
              className="min-h-9 rounded-[8px] px-2.5 text-[13px] font-medium text-link hover:bg-raised"
            >
              Full screen
            </button>
          </Dialog.Trigger>
          <Dialog.Portal>
            <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
            <Dialog.Content className="fixed inset-3 z-50 flex flex-col gap-3 overflow-auto rounded-2xl border border-line-strong bg-surface p-5 sm:inset-8">
              <div className="flex items-start gap-3">
                <div className="flex flex-1 flex-col gap-1">
                  <Dialog.Title className="m-0 text-lg font-semibold">{chart.title}</Dialog.Title>
                  <Dialog.Description className="m-0 text-[13px] text-muted">{chart.caption}</Dialog.Description>
                </div>
                <Dialog.Close className="min-h-10 rounded-[10px] border border-line-strong px-4 text-sm">
                  Close
                </Dialog.Close>
              </div>
              <div className="flex flex-wrap gap-1.5">{switches}</div>
              <Plot chart={chart} figure={figure} height={compact ? 360 : 560} compact={compact} />
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
        <Action onClick={() => void saveImage()} label={`Save "${chart.title}" as an image`}>
          Save image
        </Action>
      </div>
      {showNumbers && <NumbersView chart={chart} />}
    </figure>
  )
}
