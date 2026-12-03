import * as Dialog from '@radix-ui/react-dialog'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { ApiError } from '@/api/client'
import { deleteReport, useMyReports, type ReportSummary } from '@/api/reports'
import { useToast } from '@/components/Toast'
import { useAuth } from '@/features/auth/context'
import { ChatTeaser } from '@/features/report/ChatTeaser'
import { ABOUT_ALL } from '@/features/report/chatWords'
import { elapsedText, timeLeft } from '@/features/report/time'
import { usePageTitle } from '@/lib/pageTitle'

// /reports: everything the person has run, newest first, each opening its report. A finished report can be
// deleted (its files go for good; it still counts towards the day's and month's reports).

const STATUS = {
  done: { label: 'Done', className: 'bg-good-bg text-good' },
  failed: { label: "Didn't finish", className: 'bg-bad-bg text-bad' },
  running: { label: 'Running', className: 'bg-raised text-band-3-ink' },
  queued: { label: 'Waiting', className: 'bg-raised text-band-3-ink' },
} as const

function started(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

function progressLine(r: ReportSummary): string {
  if (r.status === 'done' && r.finished_at) {
    const seconds = (Date.parse(r.finished_at) - Date.parse(r.created_at)) / 1000
    return `finished in ${elapsedText(seconds)}`
  }
  if (r.status === 'failed') return "didn't finish"
  return r.step || 'waiting to start'
}

function expiryLine(expiresAt: string): string {
  const left = timeLeft(expiresAt, Date.now())
  const days = `${left.days} day${left.days === 1 ? '' : 's'}`
  const hours = `${left.hours} hour${left.hours === 1 ? '' : 's'}`
  return `Deleted in ${days} ${hours} unless you sign up`
}

function Placeholders() {
  return (
    <div aria-busy="true" aria-label="Loading your reports" className="flex flex-col gap-2.5">
      {['w-[38%]', 'w-[30%]', 'w-[42%]'].map((width) => (
        <div key={width} className="flex items-center gap-3.5 rounded-[14px] border border-line bg-surface p-4.5">
          <div className="flex flex-1 flex-col gap-2.5">
            <span className={`bone block h-3.5 rounded-md bg-line ${width}`} />
            <span className="bone block h-3 w-[46%] rounded-md bg-raised" />
          </div>
          <span className="bone block h-6.5 w-16 rounded-full bg-raised" />
          <span className="bone block h-10 w-19 rounded-[10px] bg-raised" />
        </div>
      ))}
    </div>
  )
}

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col items-start gap-3 rounded-[14px] border border-line bg-surface p-7">
      <h2 className="m-0 text-xl font-semibold">{title}</h2>
      <div className="text-[15px] text-muted">{children}</div>
    </section>
  )
}

export function MyReportsPage() {
  const auth = useAuth()
  const reports = useMyReports()
  const queryClient = useQueryClient()
  const [confirming, setConfirming] = useState<ReportSummary | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [toast, say] = useToast()
  const guest = auth.viewer === 'guest'
  usePageTitle('My reports - Strata')

  async function remove(report: ReportSummary) {
    setDeleting(true)
    try {
      await deleteReport(report.report_id, await auth.getToken())
      say(`${report.dataset_name ?? 'Report'} deleted`)
    } catch (error) {
      // Already gone (404) is what the person wanted; anything else is said as the server put it
      if (!(error instanceof ApiError && error.status === 404)) {
        say(error instanceof Error ? error.message : "The report couldn't be deleted. Please try again.")
      }
    } finally {
      setDeleting(false)
      setConfirming(null)
      void queryClient.invalidateQueries({ queryKey: ['my-reports'] })
    }
  }

  let body: React.ReactNode
  if (!auth.ready) {
    body = <Placeholders />
  } else if (!auth.enabled) {
    body = (
      <Panel title="Accounts aren't set up here">
        This copy of Strata runs without sign-in, so reports aren't kept in a list. Each report opens at its own
        address.
      </Panel>
    )
  } else if (auth.viewer === 'none') {
    body = (
      <Panel title="Sign in to see your reports">
        <p className="m-0">
          Your reports are private to you. <Link to="/signin">Sign in</Link>, or{' '}
          <Link to="/">analyse a file as a guest</Link>.
        </p>
      </Panel>
    )
  } else if (reports.isPending) {
    body = <Placeholders />
  } else if (reports.error) {
    body = (
      <Panel title="Your reports couldn't load">
        <p className="m-0">{reports.error.message}</p>
        <button
          type="button"
          onClick={() => void reports.refetch()}
          className="mt-3 min-h-11 rounded-[10px] border border-line-strong px-4 text-text"
        >
          Try again
        </button>
      </Panel>
    )
  } else if (reports.data.reports.length === 0) {
    body = (
      <p className="m-0 rounded-[14px] border border-line bg-surface p-7 text-center text-[15px] text-muted">
        No reports yet. Upload a file to make your first one.
      </p>
    )
  } else {
    body = (
      <ul className="m-0 flex list-none flex-col gap-2.5 p-0">
        {reports.data.reports.map((r) => {
          const status = STATUS[r.status]
          const running = r.status === 'queued' || r.status === 'running'
          const name = r.dataset_name ?? 'Untitled file'
          return (
            <li
              key={r.report_id}
              className="flex flex-wrap items-center gap-3.5 rounded-[14px] border border-line bg-surface px-4.5 py-4"
            >
              <div className="flex min-w-0 flex-[1_1_320px] flex-col gap-1.5">
                <Link
                  to={`/reports/${r.report_id}`}
                  className="truncate font-mono text-base font-semibold text-text no-underline hover:underline"
                >
                  {name}
                </Link>
                <span className="text-sm text-muted">
                  Started {started(r.created_at)} · {progressLine(r)}
                </span>
                {r.expires_at && <span className="text-sm text-good">{expiryLine(r.expires_at)}</span>}
              </div>
              <span className={`rounded-full px-2.5 py-1 text-[13px] font-semibold ${status.className}`}>
                {status.label}
              </span>
              <button
                type="button"
                onClick={() => setConfirming(r)}
                disabled={running}
                aria-label={`Delete ${name}`}
                title={running ? 'A report can be deleted once it has finished' : undefined}
                className="min-h-11 rounded-[10px] border border-bad-line px-3.5 text-sm text-danger disabled:cursor-not-allowed disabled:border-line disabled:text-faint"
              >
                Delete
              </button>
            </li>
          )
        })}
      </ul>
    )
  }

  const listed = auth.enabled && auth.viewer !== 'none'
  return (
    <div className="mx-auto flex w-full max-w-[960px] flex-col gap-6 px-6 pt-12 pb-24">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1.5">
          <h1 className="m-0 text-3xl font-bold">My reports</h1>
          {listed && (
            <p className="m-0 text-[15px] text-muted">
              {guest ? 'Your guest report. Sign up to keep it beyond 7 days.' : 'Newest first. Only you can see these.'}
            </p>
          )}
        </div>
        <Link
          to="/"
          className="inline-flex min-h-11 items-center rounded-[10px] bg-primary px-4.5 text-[15px] font-semibold text-on-primary no-underline"
        >
          New report
        </Link>
      </div>

      {body}

      {listed && (
        <p className="m-0 text-[13px] text-faint">
          A report can be deleted once it has finished. Deleting removes its results, charts, PDF and notebook.
        </p>
      )}

      <Dialog.Root open={confirming !== null} onOpenChange={(open) => !open && !deleting && setConfirming(null)}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-40 bg-black/70" />
          <Dialog.Content className="fixed top-1/2 left-1/2 z-50 flex w-[calc(100%-48px)] max-w-[440px] -translate-x-1/2 -translate-y-1/2 flex-col gap-3.5 rounded-2xl border border-line-strong bg-surface p-6">
            <Dialog.Title className="m-0 text-xl font-bold break-all">
              Delete {confirming?.dataset_name ?? 'this report'}?
            </Dialog.Title>
            <Dialog.Description className="m-0 text-[15px] leading-relaxed text-text-2">
              Its results, charts, PDF and notebook are deleted for good. It still counts towards today's and this
              month's reports.
            </Dialog.Description>
            <div className="flex flex-wrap justify-end gap-2.5">
              <Dialog.Close
                disabled={deleting}
                className="min-h-11 rounded-[10px] border border-line-strong bg-raised px-4 text-[15px]"
              >
                Cancel
              </Dialog.Close>
              <button
                type="button"
                disabled={deleting}
                onClick={() => confirming && void remove(confirming)}
                className="min-h-11 rounded-[10px] bg-danger px-4 text-[15px] font-semibold text-on-danger disabled:opacity-60"
              >
                {deleting ? 'Deleting...' : 'Delete report'}
              </button>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

      {toast}
      {listed && <ChatTeaser words={ABOUT_ALL} />}
    </div>
  )
}
