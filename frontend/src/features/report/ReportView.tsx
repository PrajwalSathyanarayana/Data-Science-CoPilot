import { useMemo, useState } from 'react'

import { apiUrl } from '@/api/client'
import type { PublicReport } from '@/api/report'
import { useToast } from '@/components/Toast'
import { openLink } from '@/lib/navigate'

import { ChartView } from './ChartView'
import { ChatTeaser } from './ChatTeaser'
import { GuestCountdown } from './GuestCountdown'
import { Insights } from './Insights'
import { CATEGORY_DOTS, placeCharts, shown, type Filter } from './placing'
import { Hypotheses, Models } from './Suggestions'

// A finished report, in the order people read it: what was predicted, what stood out, the insights with their
// charts, what to test next, the models, and the downloads. The same view will show the sample reports.

const FLAG_LABELS: Record<string, string> = {
  class_imbalance: 'Rare outcome',
  skewed_distribution: 'Long tail',
  date_column: 'Dates found',
}
const FLAG_COLOURS: Record<string, string> = {
  class_imbalance: 'text-band-1-ink',
  skewed_distribution: 'text-band-4',
  date_column: 'text-band-3-ink',
}
const PROBLEM_KINDS: Record<string, string> = {
  classification: 'a category',
  regression: 'a number',
}
const DOWNLOADS = [
  { file: 'report.pdf', label: 'PDF report', long: 'Download PDF' },
  { file: 'notebook.ipynb', label: 'Notebook', long: 'Download notebook' },
] as const

function DownloadIcon() {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M12 4v12" />
      <path d="M7 11l5 5 5-5" />
      <path d="M5 20h14" />
    </svg>
  )
}

// The section after the insights with the charts no insight uses (the PDF and notebook use the same words)
export const MORE_CHARTS_TITLE = 'More about your data'
export const MORE_CHARTS_NOTE =
  "Charts of the columns and pairs that no insight above uses. They show the data's shape; nothing in them stood out enough for an insight."

interface Props {
  report: PublicReport
  datasetName: string
  createdAt: string
  expiresAt?: string | null // a guest's report: deleted at this time
  // Fresh download links (they work for an hour), asked for when a button is pressed
  getDownloads: () => Promise<Record<string, string>>
  // A sample report on made-up data: a column set for the sample wasn't chosen by the visitor, so "chosen by you"
  // is left out ("chosen by Strata" stays)
  sample?: boolean
  notice?: React.ReactNode // shown above the report, e.g. the sample report strip
}

export function ReportView({ report, datasetName, createdAt, expiresAt, getDownloads, sample = false, notice }: Props) {
  const placed = useMemo(() => placeCharts(report.insights, report.charts), [report])
  const owner = useMemo(() => {
    const map = new Map<string, number>()
    placed.forEach((p) => p.charts.forEach((c) => map.set(c.id, p.insight.number)))
    return map
  }, [placed])
  const otherCharts = report.charts.filter((c) => !owner.has(c.id))
  const hasInsights = report.findings_kind === 'insights' && placed.length > 0

  const [filter, setFilter] = useState<Filter>('all')
  const [open, setOpen] = useState<Set<number>>(
    () => new Set(report.insights.filter((i) => i.key_finding).map((i) => i.number)),
  )
  const [chartsOpen, setChartsOpen] = useState(!hasInsights)
  const [toast, say] = useToast()

  // Going to a chart opens whatever holds it first, then scrolls once it is on the page
  function jump(chartId: string) {
    const number = owner.get(chartId)
    if (number !== undefined) {
      if (!shown(placed, filter).some((p) => p.insight.number === number)) setFilter('all')
      setOpen((o) => new Set(o).add(number))
    } else {
      setChartsOpen(true)
    }
    // The opened section is on the page after this render
    setTimeout(() =>
      document.getElementById(`chart-${chartId}`)?.scrollIntoView?.({ behavior: 'smooth', block: 'start' }),
    )
  }

  async function download(file: string) {
    try {
      const links = await getDownloads()
      const link = links[file]
      if (!link) {
        say(`${file} isn't available for this report.`)
        return
      }
      say(`Downloading ${file}`)
      openLink(apiUrl(link)) // the server sends its links as /api/... paths
    } catch {
      say("The download couldn't start. Please try again.")
    }
  }

  const plan = report.plan
  const label = (column: string) => plan.column_labels[column] ?? column
  const target = plan.target_column
  const kind = PROBLEM_KINDS[plan.problem_type]
  const shape = [
    new Date(createdAt).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }),
    report.rows != null ? `${report.rows.toLocaleString()} rows` : null,
    report.columns != null ? `${report.columns.toLocaleString()} columns` : null,
  ].filter(Boolean)

  const jumps = [
    plan.flags.length > 0 && { label: 'Spotted in your data', href: '#spotted' },
    { label: hasInsights ? 'Insights' : 'Findings', href: '#insights' },
    otherCharts.length > 0 && { label: hasInsights ? MORE_CHARTS_TITLE : 'Charts', href: '#charts' },
    report.suggestions && { label: 'Hypotheses', href: '#hypotheses' },
    report.suggestions && { label: report.suggestions.section === 'groups' ? 'Groups' : 'Models', href: '#models' },
    { label: 'Downloads', href: '#downloads' },
  ].filter((j): j is { label: string; href: string } => Boolean(j))

  return (
    <div className="flex flex-col gap-10">
      {expiresAt && <GuestCountdown expiresAt={expiresAt} />}
      {notice}

      <header className="flex flex-wrap items-end justify-between gap-5">
        <div className="flex min-w-0 flex-col gap-2">
          <p className="m-0 text-sm text-faint">Report · {shape.join(' · ')}</p>
          <h1 className="m-0 font-mono text-[34px] font-bold tracking-tight break-all">{datasetName}</h1>
          <p className="m-0 text-base text-text-2">
            {target ? (
              <>
                Predicting <strong className="text-text">{label(target)}</strong>
                {kind && ` (${kind})`}
                {plan.chosen_by &&
                  !(sample && plan.chosen_by === 'you') &&
                  `, chosen by ${plan.chosen_by === 'you' ? 'you' : 'Strata'}`}
              </>
            ) : plan.problem_type === 'clustering' ? (
              'No column to predict: Strata looked for natural groups in the rows.'
            ) : (
              'No column to predict was chosen.'
            )}
          </p>
        </div>
        <div className="flex flex-wrap gap-2.5">
          {DOWNLOADS.map((d) => (
            <button
              key={d.file}
              type="button"
              onClick={() => void download(d.file)}
              className="inline-flex min-h-11 items-center gap-2 rounded-[10px] border border-line-strong bg-raised px-4 text-[15px] font-medium"
            >
              <DownloadIcon />
              {d.label}
            </button>
          ))}
        </div>
      </header>

      <nav
        aria-label="Report sections"
        className="sticky top-0 z-10 -mx-6 -mt-3 flex gap-1.5 overflow-x-auto border-b border-line bg-bg px-6 py-2.5 whitespace-nowrap"
      >
        {jumps.map((j) => (
          <a
            key={j.href}
            href={j.href}
            onClick={() => j.href === '#charts' && setChartsOpen(true)}
            className="inline-flex min-h-10 shrink-0 items-center rounded-full border border-line-strong px-3.5 text-sm font-medium text-text-2 no-underline"
          >
            {j.label}
          </a>
        ))}
      </nav>

      {plan.rationale && (
        <p className="m-0 rounded-[14px] border border-line bg-surface px-5 py-4.5 text-base leading-relaxed text-text-2">
          {plan.rationale}
        </p>
      )}

      {plan.flags.length > 0 && (
        <section id="spotted" aria-labelledby="spotted-title" className="flex scroll-mt-20 flex-col gap-3.5">
          <h2 id="spotted-title" className="m-0 text-[22px] font-bold">
            Spotted in your data
          </h2>
          <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,280px),1fr))] gap-3">
            {plan.flags.map((f) => (
              <article
                key={`${f.kind}-${f.column}`}
                className="flex flex-col gap-2 rounded-xl border border-line bg-surface p-4"
              >
                <span className={`text-[13px] font-semibold ${FLAG_COLOURS[f.kind] ?? 'text-band-3-ink'}`}>
                  {FLAG_LABELS[f.kind] ?? 'Noticed'}
                </span>
                <span className="text-[15px] font-semibold">{label(f.column)}</span>
                <span className="text-sm leading-normal text-muted">
                  {f.detail.charAt(0).toUpperCase() + f.detail.slice(1)}
                </span>
              </article>
            ))}
          </div>
        </section>
      )}

      <section id="insights" aria-labelledby="insights-title" className="flex scroll-mt-20 flex-col gap-3.5">
        <div className="flex flex-col gap-1.5">
          <h2 id="insights-title" className="m-0 text-[22px] font-bold">
            {hasInsights ? 'Insights' : 'Findings'}
          </h2>
          <p className="m-0 text-[15px] text-muted">
            {hasInsights
              ? 'Each insight shows the charts behind it. Every number was checked against the calculations from your file. Point at a chart to see exact values.'
              : 'What the analysis measured, grouped by kind.'}
          </p>
        </div>
        {report.show_note && (
          <p className="m-0 rounded-xl border border-warn-line bg-warn-bg px-4 py-3 text-[15px] font-medium text-warn">
            Some of these findings may need a closer look. Check them against their charts before relying on them.
          </p>
        )}
        {hasInsights ? (
          <Insights
            placed={placed}
            allCharts={report.charts}
            filter={filter}
            onFilter={setFilter}
            open={open}
            onToggle={(number, now) =>
              setOpen((o) => {
                const next = new Set(o)
                if (now) next.add(number)
                else next.delete(number)
                return next
              })
            }
            onJump={jump}
          />
        ) : report.findings.length > 0 ? (
          <ul className="m-0 flex list-none flex-col gap-2.5 p-0">
            {report.findings.map((f) => (
              <li key={f.text} className="flex gap-3 rounded-xl border border-line bg-surface px-4.5 py-3.5">
                <span aria-hidden="true" className={`mt-2 size-2 shrink-0 rounded-full ${CATEGORY_DOTS[f.category]}`} />
                <span className="flex flex-col gap-1">
                  <span className="text-xs font-semibold text-faint">{f.category_label}</span>
                  <span className="text-[15px] leading-relaxed">{f.text}</span>
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="m-0 text-[15px] text-muted">
            No written findings this time. The charts below show what was measured.
          </p>
        )}
      </section>

      {otherCharts.length > 0 && (
        <details
          id="charts"
          open={chartsOpen}
          onToggle={(e) => setChartsOpen((e.currentTarget as HTMLDetailsElement).open)}
          className="scroll-mt-20 rounded-[14px] border border-line bg-surface"
        >
          <summary className="flex min-h-11 cursor-pointer list-none flex-col gap-1 px-5 py-4.5 [&::-webkit-details-marker]:hidden">
            <span className="text-[22px] font-bold">{hasInsights ? MORE_CHARTS_TITLE : 'Charts'}</span>
            <span className="text-sm text-muted">
              {hasInsights
                ? `${MORE_CHARTS_NOTE} ${otherCharts.length} chart${otherCharts.length === 1 ? '' : 's'}.`
                : `${otherCharts.length} chart${otherCharts.length === 1 ? '' : 's'} from your file.`}{' '}
              <span className="text-link">{chartsOpen ? 'Hide them' : 'Show them'}</span>
            </span>
          </summary>
          {chartsOpen && (
            <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,380px),1fr))] gap-3 px-5 pb-5">
              {otherCharts.map((chart) => (
                <ChartView key={chart.id} chart={chart} charts={report.charts} onJump={jump} />
              ))}
            </div>
          )}
        </details>
      )}

      {report.suggestions && <Hypotheses suggestions={report.suggestions} />}
      {report.suggestions && <Models suggestions={report.suggestions} />}

      {report.loading_notes.length > 0 && (
        <section aria-labelledby="read-title" className="flex flex-col gap-2">
          <h2 id="read-title" className="m-0 text-base font-semibold">
            How your file was read
          </h2>
          <ul className="m-0 flex flex-col gap-1 pl-5 text-sm text-muted">
            {report.loading_notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </section>
      )}

      <section
        id="downloads"
        aria-labelledby="dl-title"
        className="flex scroll-mt-20 flex-wrap items-center justify-between gap-4 rounded-[14px] border border-line bg-surface p-5"
      >
        <div className="flex max-w-[560px] flex-col gap-1.5">
          <h2 id="dl-title" className="m-0 text-xl font-bold">
            Take it with you
          </h2>
          <p className="m-0 text-sm leading-normal text-muted">
            The PDF has the same charts as this page. The notebook re-computes the numbers from your file, so anyone can
            check them.
          </p>
        </div>
        <div className="flex flex-wrap gap-2.5">
          {DOWNLOADS.map((d, n) => (
            <button
              key={d.file}
              type="button"
              onClick={() => void download(d.file)}
              className={
                n === 0
                  ? 'inline-flex min-h-11 items-center rounded-[10px] bg-primary px-4.5 text-[15px] font-semibold text-on-primary'
                  : 'inline-flex min-h-11 items-center rounded-[10px] border border-line-strong px-4.5 text-[15px] font-medium'
              }
            >
              {d.long}
            </button>
          ))}
        </div>
      </section>

      {toast}
      <ChatTeaser />
    </div>
  )
}
