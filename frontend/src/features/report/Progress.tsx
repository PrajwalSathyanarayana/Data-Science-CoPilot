import { useEffect, useState } from 'react'
import { Link } from 'react-router'

import { STEPS, type ReportStatus } from '@/api/report'

import { elapsedText } from './time'

// While the analysis runs: the five bands moving, the step it's on, every step ticked off as it passes, and the
// time so far. The page asks the server again every 2 seconds (see useReportStatus), so nothing here guesses.

function useSecondsSince(startIso: string): number {
  const start = Date.parse(startIso)
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  return Number.isNaN(start) ? 0 : (now - start) / 1000
}

const BANDS = ['bg-band-1 w-full', 'bg-band-2 w-[92%]', 'bg-band-3 w-[84%]', 'bg-band-4 w-[76%]', 'bg-band-5 w-[68%]']

export function Progress({ status }: { status: ReportStatus }) {
  const seconds = useSecondsSince(status.created_at)
  const current = STEPS.indexOf((status.step ?? '') as (typeof STEPS)[number])
  const at = current === -1 ? 0 : current
  const name = status.dataset_name ?? 'your file'

  return (
    <section
      aria-labelledby="run-title"
      className="flex flex-col items-center gap-7 rounded-2xl border border-line bg-surface px-8 py-9 text-center"
    >
      <div aria-hidden="true" className="flex w-[220px] flex-col gap-[9px]">
        {BANDS.map((band, n) => (
          <span
            key={band}
            className={`wave block h-2.5 rounded-md ${band}`}
            style={{ animationDelay: `${n * 0.1}s` }}
          />
        ))}
      </div>
      <div className="flex flex-col gap-2">
        <h1 id="run-title" className="m-0 text-[26px] font-bold break-all">
          Analysing {name}
        </h1>
        <p aria-live="polite" className="m-0 text-[17px] text-text-2">
          Now: {STEPS[at]}
        </p>
        <p className="m-0 text-[15px] text-text-2 tabular-nums">
          {elapsedText(seconds)} so far · usually a minute or two
        </p>
        <p className="m-0 text-sm text-faint">
          You can leave this page: the report is saved to <Link to="/reports">My reports</Link>.
        </p>
      </div>
      <ol className="m-0 flex w-full max-w-[420px] list-none flex-col gap-1 p-0 text-left">
        {STEPS.map((step, n) => {
          const done = n < at
          const now = n === at
          return (
            <li
              key={step}
              className={`flex min-h-[30px] items-center gap-3 text-[15px] ${
                done ? 'text-muted' : now ? 'text-text' : 'text-faint'
              }`}
            >
              <span
                aria-hidden="true"
                className={`size-[18px] shrink-0 rounded-full border-2 ${
                  done ? 'border-band-1 bg-band-1' : now ? 'border-band-3' : 'border-line-strong'
                }`}
              />
              <span>{step.charAt(0).toUpperCase() + step.slice(1)}</span>
              <span className="sr-only">{done ? '(done)' : now ? '(in progress)' : ''}</span>
            </li>
          )
        })}
      </ol>
    </section>
  )
}

// The analysis stopped: the server's own message, and whether it counts against the person's limits
export function Failed({ status }: { status: ReportStatus }) {
  const ours = status.counts_toward_limit === false
  return (
    <section
      role="alert"
      aria-labelledby="fail-title"
      className="flex flex-col gap-3.5 rounded-2xl border border-bad-line bg-surface p-8"
    >
      <h1 id="fail-title" className="m-0 text-2xl font-bold">
        The analysis didn't finish
      </h1>
      <p className="m-0 text-base leading-relaxed text-text">
        {status.error ?? 'Something went wrong while analysing this file. Please try again, or try a different file.'}
      </p>
      {status.counts_toward_limit !== undefined && status.counts_toward_limit !== null && (
        <p className={`m-0 text-[15px] leading-relaxed ${ours ? 'text-good' : 'text-muted'}`}>
          {ours
            ? "This one doesn't count against your limit: the problem was on our side."
            : 'This counts as a report, because the problem was in the file.'}
        </p>
      )}
      <div className="mt-1.5 flex flex-wrap gap-2.5">
        <Link
          to="/"
          className="inline-flex min-h-11 items-center rounded-[10px] bg-primary px-5 font-semibold text-on-primary no-underline"
        >
          Upload a file
        </Link>
        <Link
          to="/reports"
          className="inline-flex min-h-11 items-center rounded-[10px] border border-line-strong px-4 text-text no-underline"
        >
          My reports
        </Link>
      </div>
    </section>
  )
}
