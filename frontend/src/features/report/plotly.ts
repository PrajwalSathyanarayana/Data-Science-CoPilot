// The charting library, loaded only when a chart is about to be drawn: it is large, and pages without charts
// never need it. Plotly's cartesian bundle has every trace the report uses (bar, box, heatmap, histogram, scatter)
// at about a third of the full library's size. The few calls the report page makes are listed here, so tests can stand in for the library.

export type PlotEvent = { points?: Array<{ curveNumber?: number; pointNumber?: number | number[] }> }

export type PlotElement = HTMLDivElement & {
  on?: (event: string, handler: (event: PlotEvent) => void) => void
  removeAllListeners?: (event: string) => void
}

export interface PlotlyApi {
  react: (el: HTMLElement, data: unknown[], layout: object, config: object) => Promise<unknown>
  restyle: (el: HTMLElement, update: object, traces?: number[]) => Promise<unknown>
  purge: (el: HTMLElement) => void
  downloadImage: (figure: object, options: object) => Promise<string>
}

let loading: Promise<PlotlyApi> | null = null

export function loadPlotly(): Promise<PlotlyApi> {
  loading ??= import('plotly.js-cartesian-dist-min').then((module) => module.default as unknown as PlotlyApi)
  return loading
}
