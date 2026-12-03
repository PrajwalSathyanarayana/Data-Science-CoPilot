import { useEffect } from 'react'
import { Link, useLocation } from 'react-router'

import { UploadCard } from '@/features/upload/UploadCard'
import { SAMPLES, STEPS, TRUST } from '@/features/home/content'
import { Intro } from '@/features/home/Intro'
import { TrustJourney } from '@/features/home/TrustJourney'

const sectionTitle = 'm-0 text-[30px] font-bold tracking-tight'

// The home page: what Strata does, the upload area, four sample reports, how it works, and why the numbers can
// be trusted.
export function HomePage() {
  // The router changes the address for links like "Sample reports" (/#samples) but doesn't scroll, so the page
  // scrolls to the named section itself. The location key changes on every click, so a second click works too.
  const { hash, key } = useLocation()
  useEffect(() => {
    if (!hash) return
    const frame = requestAnimationFrame(() =>
      document.getElementById(hash.slice(1))?.scrollIntoView?.({ behavior: 'smooth', block: 'start' }),
    )
    return () => cancelAnimationFrame(frame)
  }, [hash, key])

  return (
    <>
      <Intro />
      <div className="mx-auto flex max-w-[1200px] flex-col gap-24 px-6 pt-16 pb-24">
        <section
          aria-labelledby="hero-title"
          className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,440px),1fr))] items-center gap-12"
        >
          <div className="flex flex-col gap-5">
            <h1
              id="hero-title"
              className="m-0 text-[clamp(2.2rem,5vw,3.25rem)] leading-[1.08] font-bold tracking-tight"
            >
              Upload a spreadsheet. Get an analyst's report.
            </h1>
            <p className="m-0 text-lg leading-relaxed text-muted">
              Strata reads your CSV or Excel file, works out the statistics in Python, and has AI explain what they
              mean: insights, charts, hypotheses to test and models to try. You get a PDF and a notebook that
              re-computes every number.
            </p>
            <div>
              <a
                href="#samples"
                className="inline-flex min-h-11 items-center rounded-[10px] border border-line-strong px-4.5 text-[15px] font-medium text-text no-underline hover:bg-raised"
              >
                See a sample report first
              </a>
            </div>
          </div>
          <UploadCard />
        </section>

        <section id="samples" aria-labelledby="samples-title" className="flex scroll-mt-6 flex-col gap-6">
          <div className="flex flex-col gap-2">
            <h2 id="samples-title" className={sectionTitle}>
              See it on sample data
            </h2>
            <p className="m-0 text-muted">
              Four made-up datasets, one per kind of question. Each report is a real Strata run: open it, or download
              the file and analyse it yourself.
            </p>
          </div>
          <ul className="m-0 grid list-none grid-cols-[repeat(auto-fit,minmax(min(100%,260px),1fr))] gap-4 p-0">
            {SAMPLES.map((s) => (
              <li key={s.slug} className="flex flex-col gap-3.5 rounded-[14px] border border-line bg-surface p-5">
                <span className="flex items-center gap-2.5">
                  <span aria-hidden="true" className={`size-2.5 rounded-[3px] ${s.band}`} />
                  <span className="text-[13px] font-semibold tracking-[0.08em] text-text-2 uppercase">{s.domain}</span>
                </span>
                <h3 className="m-0 text-lg leading-snug font-semibold">{s.question}</h3>
                <p className="m-0 font-mono text-[13px] text-faint">
                  {s.file} · {s.type}
                </p>
                <p className="m-0 text-sm leading-relaxed text-muted">{s.shows}</p>
                <Link
                  to={`/samples/${s.slug}`}
                  className="mt-auto inline-flex min-h-11 w-fit items-center rounded-[10px] border border-line-strong bg-raised px-3.5 text-sm font-semibold text-text no-underline"
                >
                  Open report
                </Link>
              </li>
            ))}
          </ul>
        </section>

        <section aria-labelledby="how-title" className="flex flex-col gap-6">
          <h2 id="how-title" className={sectionTitle}>
            How it works
          </h2>
          <ol className="m-0 grid list-none grid-cols-[repeat(auto-fit,minmax(min(100%,300px),1fr))] gap-4 p-0">
            {STEPS.map((step, i) => (
              <li key={step.title} className="flex flex-col gap-2.5 rounded-[14px] border border-line bg-surface p-5.5">
                <span className={`text-sm font-bold ${step.color}`}>Step {i + 1}</span>
                <span className="text-lg font-semibold">{step.title}</span>
                <span className="text-[15px] leading-relaxed text-muted">{step.text}</span>
              </li>
            ))}
          </ol>
        </section>

        <section aria-labelledby="trust-title" className="flex flex-col gap-6">
          <div className="flex flex-col gap-2">
            <h2 id="trust-title" className={sectionTitle}>
              Why you can trust the numbers
            </h2>
            <p className="m-0 text-muted">
              AI is good at explaining and bad at arithmetic, so Strata never asks it to calculate.
            </p>
          </div>
          <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,340px),1fr))] items-stretch gap-6">
            <TrustJourney />
            <ul className="m-0 flex list-none flex-col justify-between gap-3.5 p-0">
              {TRUST.map((t) => (
                <li
                  key={t.title}
                  className="flex flex-1 items-center gap-3.5 rounded-xl border border-line bg-surface px-4.5 py-4"
                >
                  <svg
                    width="22"
                    height="22"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="var(--primary)"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                    className="shrink-0"
                  >
                    <path d="M5 12l5 5 9-11" />
                  </svg>
                  <span className="flex flex-col gap-1">
                    <span className="font-semibold">{t.title}</span>
                    <span className="text-[15px] leading-relaxed text-muted">{t.text}</span>
                  </span>
                </li>
              ))}
            </ul>
          </div>
        </section>
      </div>
    </>
  )
}
