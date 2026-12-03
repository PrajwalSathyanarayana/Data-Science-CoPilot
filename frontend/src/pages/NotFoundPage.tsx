import { Link } from 'react-router'

import mark from '@/assets/brand/strata-mark.svg'
import { usePageTitle } from '@/lib/pageTitle'

// Unknown addresses, and reports that don't exist, aren't yours, expired or were deleted.
export function NotFoundPage() {
  usePageTitle('Page not found - Strata')
  return (
    <section className="mx-auto flex max-w-[620px] flex-col items-center gap-4.5 px-6 py-24 text-center">
      <img src={mark} alt="" width={90} height={80} className="opacity-50" />
      <h1 className="m-0 text-3xl font-bold">There's nothing here</h1>
      <p className="m-0 leading-relaxed text-muted">
        The page or report doesn't exist, or it isn't yours. A guest report is deleted 7 days after it was made, and a
        deleted report can't be brought back.
      </p>
      <div className="flex flex-wrap justify-center gap-2.5">
        <Link
          to="/"
          className="inline-flex min-h-11 items-center rounded-[10px] bg-primary px-5 text-[15px] font-semibold text-on-primary no-underline"
        >
          Go to the home page
        </Link>
        <Link
          to="/reports"
          className="inline-flex min-h-11 items-center rounded-[10px] border border-line-strong px-4.5 text-[15px] text-text no-underline"
        >
          My reports
        </Link>
      </div>
    </section>
  )
}
