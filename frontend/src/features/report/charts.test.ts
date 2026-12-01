import { describe, expect, it } from 'vitest'

import { PublicReport, type Chart } from '@/api/report'
import shopJson from '@/test/fixtures/shop-report.json'
import weatherJson from '@/test/fixtures/weather-report.json'

import {
  dimmedOpacity,
  hasFlaggedRows,
  hasManyBars,
  isLongLine,
  KNOWN_KINDS,
  numbersTable,
  pairChartFor,
  styledFigure,
  type ChartColours,
} from './charts'

// The chart rules, checked against real reports the server made (see scripts/make_frontend_fixtures.py)

const shop = PublicReport.parse(shopJson)
const weather = PublicReport.parse(weatherJson)
const every = [...shop.charts, ...weather.charts]
const COLOURS: ChartColours = { text: '#eee', muted: '#aaa', grid: '#333', surface: '#111', series: ['#38bdf8'] }

function byId(report: PublicReport, id: string): Chart {
  const chart = report.charts.find((c) => c.id === id)
  if (!chart) throw new Error(`no chart ${id}`)
  return chart
}

describe('every saved chart', () => {
  it('comes in the six kinds the page knows, and the samples cover all six', () => {
    const kinds = new Set(every.map((c) => c.kind))
    expect([...kinds].every((k) => (KNOWN_KINDS as readonly string[]).includes(k))).toBe(true)
    expect(kinds.size).toBe(KNOWN_KINDS.length)
  })

  it('gets the site colours without losing any of its series', () => {
    for (const chart of every) {
      const figure = styledFigure(chart, COLOURS)
      expect(figure.data).toHaveLength(chart.figure.data.length)
      expect(figure.layout.paper_bgcolor).toBe('rgba(0,0,0,0)')
      expect(figure.layout.template).toBeUndefined()
    }
  })

  it('has a numbers table with a value in every row', () => {
    for (const chart of every) {
      const table = numbersTable(chart)
      expect(table.rows.length, chart.id).toBeGreaterThan(0)
      for (const row of table.rows) expect(row).toHaveLength(table.headers.length)
    }
  })

  it('has no title inside the plot: the page shows it above', () => {
    const old = { ...byId(weather, 'balance_1') }
    old.figure = { ...old.figure, layout: { ...old.figure.layout, title: { text: 'Class balance' } } }
    expect(styledFigure(old, COLOURS).layout.title).toBeUndefined()
  })

  it('bar labels that look like numbers stay evenly spaced names', () => {
    expect(styledFigure(byId(weather, 'dist_4'), COLOURS).layout.xaxis).toMatchObject({ type: 'category' })
    expect(styledFigure(byId(weather, 'dist_3'), COLOURS).layout.xaxis).not.toHaveProperty('type') // a histogram
  })

  it('keeps its axis titles', () => {
    const figure = styledFigure(byId(shop, 'dist_2'), COLOURS)
    expect(figure.layout.xaxis).toMatchObject({ title: { text: 'Order value' } })
    expect(figure.layout.yaxis).toMatchObject({ title: { text: 'rows' } })
  })
})

describe('bar charts with many bars', () => {
  const many: Chart = {
    id: 'dist_9',
    kind: 'bar',
    title: 'Most common values of city',
    caption: '',
    columns: ['city'],
    figure: {
      data: [{ type: 'bar', x: Array.from({ length: 15 }, (_, n) => `city ${n}`), y: [...Array(15).keys()] }],
      layout: { xaxis: { title: { text: 'City' } }, yaxis: { title: { text: 'rows' } } },
    },
  }

  it('can be sorted biggest first', () => {
    expect(hasManyBars(many)).toBe(true)
    const figure = styledFigure(many, COLOURS, { sorted: true })
    expect((figure.data[0]!.x as string[])[0]).toBe('city 14')
    expect((figure.data[0]!.y as number[])[0]).toBe(14)
  })

  it('can be turned on their side, with the axis titles swapped and the first bar at the top', () => {
    const figure = styledFigure(many, COLOURS, { horizontal: true })
    expect(figure.data[0]).toMatchObject({ orientation: 'h' })
    expect((figure.data[0]!.y as string[])[0]).toBe('city 0')
    expect(figure.layout.xaxis).toMatchObject({ title: { text: 'rows' } })
    expect(figure.layout.yaxis).toMatchObject({ title: { text: 'City' }, autorange: 'reversed' })
  })

  it('a short bar chart has no such switches', () => {
    expect(hasManyBars(byId(weather, 'balance_1'))).toBe(false)
  })

  it('fade every bar but the one pointed at', () => {
    expect(dimmedOpacity(3, 1)).toEqual([0.45, 1, 0.45])
    expect(dimmedOpacity(3, null)).toBe(1)
  })
})

describe('other kinds', () => {
  it('long date lines get range buttons and a guide line', () => {
    const line = byId(weather, 'time_1')
    expect(isLongLine(line)).toBe(true)
    const figure = styledFigure(line, COLOURS)
    expect(figure.layout.hovermode).toBe('x')
    expect(figure.layout.xaxis).toMatchObject({ showspikes: true, rangeselector: { yanchor: 'bottom' } })
    expect(figure.layout.margin).toMatchObject({ t: 44 }) // the buttons sit above the plot, not on it
    // A saved picture has no buttons on it
    expect(styledFigure(line, COLOURS, { forImage: true }).layout.xaxis as object).not.toHaveProperty('rangeselector')
  })

  it("scatter plots can hide the outlier tool's flagged rows", () => {
    const scatter = shop.charts.find(hasFlaggedRows)!
    const hidden = styledFigure(scatter, COLOURS, { showFlagged: false })
    expect(hidden.data.find((t) => t.name === 'flagged outliers')).toMatchObject({ visible: false })
    expect(hidden.data.find((t) => t.name === 'rows')).not.toHaveProperty('visible')
  })

  it('phones get no drag-zoom, so the page still scrolls', () => {
    expect(styledFigure(byId(weather, 'balance_1'), COLOURS, { compact: true }).layout.dragmode).toBe(false)
  })

  it('a heatmap square leads to the chart of that pair of columns', () => {
    const heatmap = byId(shop, 'heatmap')
    const [a, b] = [heatmap.columns.indexOf('order_value'), heatmap.columns.indexOf('order_value_cad')]
    expect(pairChartFor(heatmap, a, b, shop.charts)?.id).toBe('rel_1')
    expect(pairChartFor(heatmap, b, a, shop.charts)?.id).toBe('rel_1')
    expect(pairChartFor(heatmap, a, a, shop.charts)).toBeNull() // a column with itself
  })

  it('tables show histogram bins as ranges, and a box plot as its five numbers', () => {
    expect(numbersTable(byId(weather, 'dist_3')).rows[0]![0]).toMatch(/ to /)
    const box = numbersTable(shop.charts.find((c) => c.kind === 'box')!)
    expect(box.rows.map((r) => r[0])).toContainEqual(expect.stringContaining('Median'))
  })

  it('a heatmap table has a row and a column per variable', () => {
    const table = numbersTable(byId(weather, 'heatmap'))
    expect(table.headers).toHaveLength(3)
    expect(table.rows).toHaveLength(2)
  })
})

describe('the charting bundle', () => {
  it('draws fast scatters as regular ones, since the page loads the smaller bundle', () => {
    const scatter = shop.charts.find((c) => c.figure.data.some((t) => t.type === 'scattergl'))!
    const types = styledFigure(scatter, COLOURS).data.map((t) => t.type)
    expect(types).not.toContain('scattergl')
    expect(types).toContain('scatter')
  })
})
