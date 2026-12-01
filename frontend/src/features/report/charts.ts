import type { Chart } from '@/api/report'

// What each chart can do on the page, decided from what the chart holds rather than from the file it came from.
// The server draws six kinds (bar, histogram, scatter, box, line, heatmap); a kind this page doesn't know is still
// drawn, just without the extras. Everything here is plain data in, plain data out, so it is tested without a
// browser drawing anything.

export const KNOWN_KINDS = ['bar', 'histogram', 'scatter', 'box', 'line', 'heatmap'] as const

type Trace = Record<string, unknown>
type Layout = Record<string, unknown>

export interface Figure {
  data: Trace[]
  layout: Layout
}

export interface ChartColours {
  text: string
  muted: string
  grid: string
  surface: string
  series: string[]
}

export interface ChartOptions {
  sorted?: boolean // biggest bar first
  horizontal?: boolean // bars on their side, for long labels
  showFlagged?: boolean // scatter: the outlier tool's flagged rows
  compact?: boolean // phones: tap for values, no drag-zoom, so the page still scrolls
  forImage?: boolean // a saved picture gets a solid background
}

const MANY_BARS = 12
const LONG_LINE = 30
const FLAGGED = 'flagged outliers'

function numbers(value: unknown): number[] {
  return Array.isArray(value) ? value.map((v) => (typeof v === 'number' ? v : Number.NaN)) : []
}

function labels(value: unknown): string[] {
  return Array.isArray(value) ? value.map((v) => (v === null || v === undefined ? '' : String(v))) : []
}

function axisTitle(layout: Layout, axis: 'xaxis' | 'yaxis'): string {
  const title = (layout[axis] as { title?: { text?: unknown } } | undefined)?.title?.text
  return typeof title === 'string' ? title : ''
}

// A bar chart with one series and many categories: it can be sorted and turned on its side
export function hasManyBars(chart: Chart): boolean {
  const traces = chart.figure.data
  return chart.kind === 'bar' && traces.length === 1 && labels(traces[0]?.x).length > MANY_BARS
}

export function isLongLine(chart: Chart): boolean {
  return chart.kind === 'line' && chart.figure.data.some((t) => labels(t.x).length > LONG_LINE)
}

export function hasFlaggedRows(chart: Chart): boolean {
  return chart.kind === 'scatter' && chart.figure.data.some((t) => t.name === FLAGGED)
}

function looksLikeDates(values: string[]): boolean {
  return values.length > 0 && values.every((v) => /^\d{4}-\d{2}(-\d{2})?/.test(v))
}

// The chart as Plotly draws it on this page: the server's figure with the site's colours and the chosen switches
export function styledFigure(chart: Chart, colours: ChartColours, options: ChartOptions = {}): Figure {
  const source = chart.figure
  // The server's fast scatter ("scattergl") is drawn as a regular scatter: charts hold at most 2,000 points, and
  // the page's charting bundle leaves the fast kind out
  let data: Trace[] = source.data.map((trace) =>
    trace.type === 'scattergl' ? { ...trace, type: 'scatter' } : { ...trace },
  )
  const layout: Layout = { ...source.layout }
  delete layout.template
  delete layout.title // the page shows the chart's title above it; older reports also had it inside the plot
  let xTitle = axisTitle(layout, 'xaxis')
  let yTitle = axisTitle(layout, 'yaxis')

  if (hasManyBars(chart) && (options.sorted || options.horizontal)) {
    const trace = data[0]!
    let pairs = labels(trace.x).map((x, n) => [x, numbers(trace.y)[n] ?? 0] as const)
    if (options.sorted) pairs = [...pairs].sort((a, b) => b[1] - a[1])
    const xs = pairs.map((p) => p[0])
    const ys = pairs.map((p) => p[1])
    if (options.horizontal) {
      data = [{ ...trace, x: ys, y: xs, orientation: 'h' }]
      ;[xTitle, yTitle] = [yTitle, xTitle]
    } else {
      data = [{ ...trace, x: xs, y: ys }]
    }
  }

  if (chart.kind === 'scatter') {
    data = data.map((t) => (t.name === FLAGGED ? { ...t, visible: options.showFlagged !== false } : t))
  }

  const axis = (title: string, extra: Layout = {}) => ({
    ...extra,
    title: title ? { text: title, font: { color: colours.text, size: 13 } } : undefined,
    automargin: true,
    gridcolor: colours.grid,
    linecolor: colours.grid,
    zerolinecolor: colours.grid,
    tickfont: { color: colours.muted, size: 12 },
  })

  const xaxis: Layout = axis(xTitle, (source.layout.xaxis as Layout | undefined) ?? {})
  const yaxis: Layout = axis(yTitle, (source.layout.yaxis as Layout | undefined) ?? {})
  const sideways = options.horizontal && hasManyBars(chart)
  if (sideways) {
    yaxis.autorange = 'reversed' // the first bar at the top, like a list
  }
  if (chart.kind === 'bar') {
    // Bar labels are names, even when they look like numbers ("1", "2", "50"): evenly spaced, never on a scale
    ;(sideways ? yaxis : xaxis).type = 'category'
  }

  let hovermode: string = 'closest'
  let top = 16
  if (chart.kind === 'line') {
    // A guide line follows the pointer, and long lines get buttons to show the latest part
    hovermode = 'x'
    Object.assign(xaxis, { showspikes: true, spikemode: 'across', spikethickness: 1, spikecolor: colours.muted })
    const xs = labels(data[0]?.x)
    if (isLongLine(chart) && looksLikeDates(xs) && !options.forImage) {
      xaxis.rangeselector = {
        buttons: [
          { count: 3, label: '3 months', step: 'month', stepmode: 'backward' },
          { count: 6, label: '6 months', step: 'month', stepmode: 'backward' },
          { step: 'all', label: 'All' },
        ],
        bgcolor: colours.surface,
        activecolor: colours.grid,
        font: { color: colours.text, size: 12 },
        y: 1.02,
        yanchor: 'bottom',
      }
      top = 44 // room for the buttons above the plot
    }
  }

  const visibleSeries = data.filter((t) => t.visible !== false && t.showlegend !== false).length
  return {
    data,
    layout: {
      ...layout,
      xaxis,
      yaxis,
      hovermode,
      dragmode: options.compact ? false : 'zoom',
      paper_bgcolor: options.forImage ? colours.surface : 'rgba(0,0,0,0)',
      plot_bgcolor: options.forImage ? colours.surface : 'rgba(0,0,0,0)',
      font: { family: 'Inter Variable, Segoe UI, Roboto, sans-serif', color: colours.text, size: 13 },
      colorway: colours.series,
      showlegend: visibleSeries > 1,
      legend: { orientation: 'h', y: -0.25, font: { color: colours.text } },
      hoverlabel: { bgcolor: colours.surface, bordercolor: colours.grid, font: { color: colours.text, size: 13 } },
      margin: { t: top, r: 12, b: 8, l: 8 },
    },
  }
}

// Bar charts: the hovered bar stays, the others fade, so its value is easy to find
export function dimmedOpacity(count: number, hovered: number | null): number[] | number {
  if (hovered === null) return 1
  return Array.from({ length: count }, (_, n) => (n === hovered ? 1 : 0.45))
}

export interface NumbersTable {
  headers: string[]
  rows: string[][]
}

function show(value: unknown): string {
  if (value === null || value === undefined || (typeof value === 'number' && Number.isNaN(value))) return ''
  if (typeof value === 'number') return value.toLocaleString(undefined, { maximumFractionDigits: 4 })
  return String(value)
}

// "Show the numbers": the values behind the chart as a table, for screen readers and for copying
export function numbersTable(chart: Chart): NumbersTable {
  const { data, layout } = chart.figure
  const xTitle = axisTitle(layout, 'xaxis') || 'Value'
  const yTitle = axisTitle(layout, 'yaxis') || 'Value'

  if (chart.kind === 'heatmap') {
    const trace = data[0] ?? {}
    const xs = labels(trace.x)
    const ys = labels(trace.y)
    const z = Array.isArray(trace.z) ? (trace.z as unknown[][]) : []
    return { headers: ['', ...xs], rows: ys.map((y, i) => [y, ...xs.map((_, j) => show(z[i]?.[j]))]) }
  }

  if (chart.kind === 'box') {
    const rows: string[][] = []
    for (const trace of data) {
      if (trace.type === 'box') {
        const name = show(trace.name) || yTitle
        for (const [label, key] of [
          ['Lowest normal value', 'lowerfence'],
          ['Lower quartile', 'q1'],
          ['Median', 'median'],
          ['Upper quartile', 'q3'],
          ['Highest normal value', 'upperfence'],
        ] as const) {
          rows.push([`${name}: ${label}`, show((trace[key] as unknown[] | undefined)?.[0])])
        }
      } else {
        numbers(trace.y).forEach((y) => rows.push(['Flagged value', show(y)]))
      }
    }
    return { headers: ['', 'Value'], rows }
  }

  if (chart.kind === 'scatter') {
    const rows: string[][] = []
    for (const trace of data) {
      const xs = numbers(trace.x)
      const ys = numbers(trace.y)
      xs.forEach((x, n) => rows.push([show(trace.name), show(x), show(ys[n])]))
    }
    return { headers: ['Series', xTitle, yTitle], rows }
  }

  // Bars, histograms and lines: one row per x value, one column per series
  const keys: string[] = []
  const cells = new Map<string, string[]>()
  data.forEach((trace, s) => {
    const xs = labels(trace.x)
    const ranges = Array.isArray(trace.customdata) ? (trace.customdata as unknown[][]) : null
    numbers(trace.y).forEach((y, n) => {
      const range = ranges?.[n]
      const key = range ? `${show(range[0])} to ${show(range[1])}` : (xs[n] ?? '')
      if (!cells.has(key)) {
        keys.push(key)
        cells.set(
          key,
          Array.from({ length: data.length }, () => ''),
        )
      }
      cells.get(key)![s] = show(y)
    })
  })
  const series = data.length > 1 ? data.map((t, s) => show(t.name) || `Series ${s + 1}`) : [yTitle]
  return { headers: [xTitle, ...series], rows: keys.map((k) => [k, ...cells.get(k)!]) }
}

// Heatmaps: a cell names two columns; their own chart, if the report has one, is where a click goes
export function pairChartFor(heatmap: Chart, row: number, column: number, charts: Chart[]): Chart | null {
  if (row === column) return null
  const a = heatmap.columns[row]
  const b = heatmap.columns[column]
  if (!a || !b) return null
  return (
    charts.find(
      (c) => c.kind !== 'heatmap' && c.columns.length === 2 && c.columns.includes(a) && c.columns.includes(b),
    ) ?? null
  )
}

// A short sentence a screen reader says for the whole chart; the numbers table has the detail
export function describe(chart: Chart): string {
  return `${chart.title}. ${chart.caption}`
}
