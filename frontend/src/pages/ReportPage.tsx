import { useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { Link, useParams } from 'react-router'

import { ApiError } from '@/api/client'
import { fetchStatus, useReportStatus } from '@/api/report'
import { useAuth } from '@/features/auth/context'
import { Failed, Progress } from '@/features/report/Progress'
import { ReportView } from '@/features/report/ReportView'
import { usePageTitle } from '@/lib/pageTitle'

// /reports/<id>: the progress while the analysis runs, then the report itself on the same address, so a link
// saved at any moment keeps working.

function Message({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col items-start gap-4 py-8">
      <h1 className="m-0 text-3xl font-bold">{title}</h1>
      <div className="m-0 max-w-[560px] text-muted">{children}</div>
      <div className="flex flex-wrap gap-2.5">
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

export function ReportPage() {
  const { reportId = '' } = useParams()
  const auth = useAuth()
  const status = useReportStatus(reportId)
  const queryClient = useQueryClient()
  const data = status.data
  const finished = data?.status === 'done' || data?.status === 'failed'

  // A finished report changes what's left and what My reports lists
  useEffect(() => {
    if (finished) {
      void queryClient.invalidateQueries({ queryKey: ['usage'] })
      void queryClient.invalidateQueries({ queryKey: ['my-reports'] })
    }
  }, [finished, queryClient])

  const name = data?.dataset_name
  const missing = status.error instanceof ApiError && status.error.status === 404
  usePageTitle(
    missing
      ? 'Report not found - Strata'
      : name
        ? data.status === 'done'
          ? `Report: ${name} - Strata`
          : `Analysing ${name} - Strata`
        : null,
  )

  let body: React.ReactNode
  if (!auth.ready || status.isPending) {
    body = (
      <p role="status" className="m-0 py-10 text-muted">
        Loading the report...
      </p>
    )
  } else if (status.error) {
    const error = status.error instanceof ApiError ? status.error : null
    if (error?.status === 404) {
      body = (
        <Message title="This report isn't here">
          <p className="m-0">
            It may have been deleted, a guest report may have reached its 7 days, or it belongs to a different account.
            Reports you can open are listed in My reports.
          </p>
        </Message>
      )
    } else if (error?.status === 401) {
      body = (
        <Message title="Sign in to see this report">
          <p className="m-0">
            {error.reason === 'two_step_needed' ? error.message : 'Reports are private to whoever started them.'}{' '}
            <Link to="/signin">Sign in</Link>
          </p>
        </Message>
      )
    } else {
      body = (
        <Message title="The report couldn't load">
          <p className="m-0">{status.error.message}</p>
        </Message>
      )
    }
  } else if (data?.status === 'done' && data.result) {
    const name = data.dataset_name ?? 'Your file'
    body = (
      <ReportView
        report={data.result}
        datasetName={name}
        createdAt={data.created_at}
        expiresAt={data.expires_at}
        getDownloads={async () => (await fetchStatus(reportId, await auth.getToken())).downloads ?? {}}
      />
    )
  } else if (data?.status === 'failed' || data?.status === 'done') {
    body = <Failed status={data} />
  } else if (data) {
    body = <Progress status={data} />
  }

  const wide = data?.status === 'done'
  return (
    <div className={`mx-auto w-full px-6 pt-9 pb-24 ${wide ? 'max-w-[1080px]' : 'max-w-[720px] pt-16'}`}>{body}</div>
  )
}
