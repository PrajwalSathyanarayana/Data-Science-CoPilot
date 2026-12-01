import type { Category, Chart, PublicReport } from '@/api/report'

// Which insight shows which chart, and which insights a filter keeps. A chart appears once, with the first insight
// that points to it; later insights link back to it.

export const CATEGORY_DOTS: Record<Category, string> = {
  target_and_modelling: 'bg-band-1',
  relationships: 'bg-band-3',
  unusual_values: 'bg-band-4',
  over_time: 'bg-band-5',
  data_quality: 'bg-band-2',
  other: 'bg-faint',
}

export type Filter = 'all' | 'key' | Category

type Insight = PublicReport['insights'][number]

export interface PlacedInsight {
  insight: Insight
  charts: Chart[] // shown with this insight
  refs: { chart: Chart; insight: number }[] // shown with an earlier insight
}

// Which insight shows which chart, in report order (independent of the filter, so a chart never moves)
export function placeCharts(insights: Insight[], charts: Chart[]): PlacedInsight[] {
  const byId = new Map(charts.map((c) => [c.id, c]))
  const firstShown = new Map<string, number>()
  return insights.map((insight) => {
    const own: Chart[] = []
    const refs: PlacedInsight['refs'] = []
    for (const id of insight.charts) {
      const chart = byId.get(id)
      if (!chart) continue
      const earlier = firstShown.get(id)
      if (earlier !== undefined) refs.push({ chart, insight: earlier })
      else {
        firstShown.set(id, insight.number)
        own.push(chart)
      }
    }
    return { insight, charts: own, refs }
  })
}

export function shown(placed: PlacedInsight[], filter: Filter): PlacedInsight[] {
  return placed.filter(
    (p) => filter === 'all' || (filter === 'key' ? p.insight.key_finding : p.insight.category === filter),
  )
}
