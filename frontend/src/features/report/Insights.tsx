import type { Category, Chart } from '@/api/report'

import { ChartView } from './ChartView'
import { CATEGORY_DOTS, shown, type Filter, type PlacedInsight } from './placing'

// The insights, each with the charts behind it. A chart appears once, with the first insight that points to it;
// later insights link back to it. Key findings start open; the others open on request, and their charts are
// drawn only then, so a long report stays quick.

interface Props {
  placed: PlacedInsight[]
  allCharts: Chart[]
  filter: Filter
  onFilter: (filter: Filter) => void
  open: Set<number>
  onToggle: (number: number, open: boolean) => void
  onJump: (chartId: string) => void
}

export function Insights({ placed, allCharts, filter, onFilter, open, onToggle, onJump }: Props) {
  const categories: { key: Category; label: string }[] = []
  for (const { insight } of placed) {
    if (!categories.some((c) => c.key === insight.category)) {
      categories.push({ key: insight.category, label: insight.category_label })
    }
  }
  const count = (f: Filter) => shown(placed, f).length
  const chips: { key: Filter; label: string }[] = [
    { key: 'all', label: 'All' },
    { key: 'key', label: 'Key findings' },
    ...categories,
  ]
  const visible = shown(placed, filter)

  return (
    <>
      <div role="group" aria-label="Filter insights" className="flex flex-wrap gap-2">
        {chips
          .filter((c) => c.key === 'all' || count(c.key) > 0)
          .map((c) => (
            <button
              key={c.key}
              type="button"
              aria-pressed={filter === c.key}
              onClick={() => onFilter(c.key)}
              className={`min-h-10 rounded-full border px-3.5 text-sm font-medium ${
                filter === c.key ? 'border-primary bg-good-bg text-text' : 'border-line-strong text-text-2'
              }`}
            >
              {c.label} ({count(c.key)})
            </button>
          ))}
      </div>

      {visible.map(({ insight, charts, refs }) => {
        const isOpen = open.has(insight.number)
        const more = charts.length
          ? `Show the details and ${charts.length === 1 ? 'chart' : `${charts.length} charts`}`
          : 'Show the details'
        return (
          <details
            key={insight.number}
            id={`insight-${insight.number}`}
            open={isOpen}
            onToggle={(e) => {
              const now = (e.currentTarget as HTMLDetailsElement).open
              if (now !== isOpen) onToggle(insight.number, now)
            }}
            className={`scroll-mt-20 rounded-[14px] border bg-surface ${
              insight.key_finding ? 'border-warn-line' : 'border-line'
            }`}
          >
            <summary className="flex min-h-11 cursor-pointer list-none flex-col gap-2 px-5 py-4.5 [&::-webkit-details-marker]:hidden">
              <span className="flex flex-wrap items-center gap-2">
                <span className="text-[13px] font-semibold text-faint">{insight.number}</span>
                <span className="inline-flex items-center gap-1.5 rounded-full border border-line-strong px-2 py-0.5 text-xs font-semibold text-text-2">
                  <span aria-hidden="true" className={`size-2 rounded-full ${CATEGORY_DOTS[insight.category]}`} />
                  {insight.category_label}
                </span>
                {insight.key_finding && (
                  <span className="rounded-full bg-warn-bg px-2 py-0.5 text-xs font-semibold text-warn">
                    Key finding
                  </span>
                )}
              </span>
              <span className="text-[17px] leading-snug font-semibold">{insight.headline}</span>
              <span className="text-sm text-link">{isOpen ? 'Hide the details' : more}</span>
            </summary>
            {isOpen && (
              <div className="flex flex-col gap-3.5 px-5 pb-5">
                <p className="m-0 text-[15px] leading-relaxed text-text-2">
                  <span className="font-semibold text-text">Technical details: </span>
                  {insight.detail}
                </p>
                {charts.length > 0 && (
                  <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,380px),1fr))] gap-3">
                    {charts.map((chart) => (
                      <ChartView key={chart.id} chart={chart} charts={allCharts} onJump={onJump} />
                    ))}
                  </div>
                )}
                {refs.map(({ chart, insight: earlier }) => (
                  <a
                    key={chart.id}
                    href={`#chart-${chart.id}`}
                    onClick={(e) => {
                      e.preventDefault()
                      onJump(chart.id)
                    }}
                    className="inline-flex min-h-9 w-fit items-center text-sm"
                  >
                    Also see "{chart.title}" with insight {earlier}
                  </a>
                ))}
              </div>
            )}
          </details>
        )
      })}
      {visible.length === 0 && <p className="m-0 text-[15px] text-muted">No insights in this group.</p>}
    </>
  )
}
