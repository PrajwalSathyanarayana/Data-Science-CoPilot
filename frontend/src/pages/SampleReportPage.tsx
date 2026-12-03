import { Link, useParams } from 'react-router'

import { ApiError, apiUrl } from '@/api/client'
import { useSampleReport } from '@/api/examples'
import { SAMPLES } from '@/features/home/content'
import { ReportView } from '@/features/report/ReportView'
import { usePageTitle } from '@/lib/pageTitle'
import { NotFoundPage } from '@/pages/NotFoundPage'

// /samples/<slug>: one of the four sample reports on made-up data, opened from the home page. It is the normal
// report page, read-only, with a strip saying what it is, its data to download, and a way to analyse your own file.

// The strip above a sample report: what it is, its made-up data to try yourself, and the way to your own report
function SampleStrip({ slug }: { slug: string }) {
  return (
    <section
      aria-label="About this sample"
      className="flex flex-wrap items-center justify-between gap-3 rounded-[14px] border border-line bg-surface px-5 py-3.5"
    >
      <p className="m-0 text-[15px] text-text-2">
        A sample report on made-up data. It is a real Strata run, shown read-only.
      </p>
      <div className="flex flex-wrap gap-2.5">
        <a
          href={apiUrl(`/api/examples/${slug}/data`)}
          download
          className="inline-flex min-h-11 items-center rounded-[10px] border border-line-strong px-4 text-[15px] font-semibold text-text no-underline"
        >
          Download the data
        </a>
        <Link
          to="/"
          className="inline-flex min-h-11 items-center rounded-[10px] bg-primary px-[18px] text-[15px] font-semibold text-on-primary no-underline"
        >
          Analyse your own file
        </Link>
      </div>
    </section>
  )
}

function Message({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col items-start gap-4 py-8">
      <h1 className="m-0 text-3xl font-bold">{title}</h1>
      <div className="m-0 max-w-[560px] text-muted">{children}</div>
      <Link
        to="/#samples"
        className="inline-flex min-h-11 items-center rounded-[10px] border border-line-strong px-4 text-text no-underline"
      >
        Back to the samples
      </Link>
    </section>
  )
}

export function SampleReportPage() {
  const { slug = '' } = useParams()
  const known = SAMPLES.some((s) => s.slug === slug)
  const sample = useSampleReport(slug)
  const data = sample.data

  usePageTitle(data?.dataset_name ? `Sample report: ${data.dataset_name} - Strata` : null)

  if (!known) return <NotFoundPage />

  let body: React.ReactNode
  if (sample.isPending) {
    body = (
      <p role="status" className="m-0 py-10 text-muted">
        Loading the sample report...
      </p>
    )
  } else if (sample.error) {
    const missing = sample.error instanceof ApiError && sample.error.status === 404
    body = missing ? (
      <Message title="This sample isn't ready yet">
        <p className="m-0">The sample reports are still being made. Please check back soon.</p>
      </Message>
    ) : (
      <Message title="The sample couldn't load">
        <p className="m-0">{sample.error.message}</p>
      </Message>
    )
  } else if (data?.result) {
    const downloads = data.downloads ?? {}
    body = (
      <ReportView
        report={data.result}
        datasetName={data.dataset_name ?? slug}
        createdAt={data.created_at}
        getDownloads={async () => downloads}
        sample
        notice={<SampleStrip slug={slug} />}
      />
    )
  }

  return <div className="mx-auto w-full max-w-[1080px] px-6 pt-9 pb-24">{body}</div>
}
