import { Link } from 'react-router'

// The home page. This step has the headline only; the upload area, sample reports, how it works and why the
// numbers can be trusted come in the next steps.
export function HomePage() {
  return (
    <section aria-labelledby="hero-title" className="mx-auto flex max-w-[1200px] flex-col gap-5 px-6 pt-16 pb-24">
      <h1
        id="hero-title"
        className="m-0 max-w-[640px] text-[clamp(2.2rem,5vw,3.25rem)] leading-[1.08] font-bold tracking-tight"
      >
        Upload a spreadsheet. Get an analyst's report.
      </h1>
      <p className="m-0 max-w-[620px] text-lg leading-relaxed text-muted">
        Strata reads your CSV or Excel file, works out the statistics in Python, and has AI explain what they mean:
        insights, charts, hypotheses to test and models to try. You get a PDF and a notebook that re-computes every
        number.
      </p>
      <div>
        <Link
          to="/analyze"
          className="inline-flex min-h-11 items-center rounded-[10px] bg-primary px-5.5 text-[15px] font-semibold text-on-primary no-underline"
        >
          Choose a file
        </Link>
      </div>
    </section>
  )
}
