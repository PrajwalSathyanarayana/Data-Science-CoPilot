import type { PlotElement, PlotEvent, PlotlyApi } from '@/features/report/plotly'

// A stand-in for the charting library in tests (jsdom can't draw): it records what each chart was asked to draw,
// and lets a test act as the person pointing at or clicking a chart.

export interface Drawn {
  el: PlotElement
  data: unknown[]
  layout: Record<string, unknown>
  config: Record<string, unknown>
}

export const drawn: Drawn[] = []
export const saved: Array<{ figure: object; options: object }> = []
const handlers = new WeakMap<HTMLElement, Map<string, (event: PlotEvent) => void>>()

export const fakePlotly: PlotlyApi = {
  react: async (el, data, layout, config) => {
    const plot = el as PlotElement
    plot.on = (event, handler) => {
      if (!handlers.has(el)) handlers.set(el, new Map())
      handlers.get(el)!.set(event, handler)
    }
    plot.removeAllListeners = (event) => handlers.get(el)?.delete(event)
    drawn.push({ el: plot, data, layout: layout as Record<string, unknown>, config: config as Record<string, unknown> })
  },
  restyle: async () => undefined,
  purge: () => undefined,
  downloadImage: async (figure, options) => {
    saved.push({ figure, options })
    return ''
  },
}

// Acts on the chart drawn in this element, as Plotly would after a click or hover
export function firePlotEvent(el: Element, event: string, payload: PlotEvent) {
  handlers.get(el as HTMLElement)?.get(event)?.(payload)
}

export function resetPlotly() {
  drawn.length = 0
  saved.length = 0
}
