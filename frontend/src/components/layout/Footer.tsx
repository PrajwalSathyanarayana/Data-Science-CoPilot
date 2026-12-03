import { Link } from 'react-router'

import mark from '@/assets/brand/strata-mark.svg'

// Read once when the page loads, not on every render
const YEAR = new Date().getFullYear()

const GROUPS = [
  {
    title: 'Product',
    links: [
      { to: '/', label: 'Analyse a file' },
      { to: '/#samples', label: 'Sample reports' },
      { to: '/reports', label: 'My reports' },
    ],
  },
  {
    title: 'Legal',
    links: [
      { to: '/legal#privacy', label: 'Privacy' },
      { to: '/legal#terms', label: 'Terms' },
    ],
  },
]

export function Footer() {
  return (
    <footer className="border-t border-line bg-bg-deep text-muted">
      <div className="mx-auto flex max-w-[1200px] flex-col gap-7 px-6 pt-10 pb-7">
        <div className="flex flex-wrap justify-between gap-8">
          <div className="flex max-w-[420px] flex-col gap-2.5">
            <div className="flex items-center gap-3">
              <img src={mark} alt="" width={36} height={32} />
              <span className="flex flex-col gap-0.5">
                <span className="text-lg font-semibold tracking-tight text-text">Strata</span>
                <span className="text-[11px] tracking-[0.16em] uppercase">AI-powered data science assistant</span>
              </span>
            </div>
            <p className="m-0 text-sm leading-relaxed">
              Turn a CSV or Excel file into an analyst's report: insights, interactive charts, hypotheses to test and
              models to try.
            </p>
          </div>
          <div className="flex flex-wrap gap-12">
            {GROUPS.map((g) => (
              <nav key={g.title} aria-label={g.title} className="flex min-w-[120px] flex-col gap-0.5">
                <span className="mb-1 text-[13px] font-semibold text-text">{g.title}</span>
                {g.links.map((l) => (
                  <Link
                    key={l.label}
                    to={l.to}
                    className="inline-flex min-h-9 items-center text-sm text-text-2 no-underline hover:text-text"
                  >
                    {l.label}
                  </Link>
                ))}
              </nav>
            ))}
            <nav aria-label="Project" className="flex min-w-[120px] flex-col gap-0.5">
              <span className="mb-1 text-[13px] font-semibold text-text">Project</span>
              <a
                href="https://github.com/PrajwalSathyanarayana/Strata"
                className="inline-flex min-h-9 items-center text-sm text-text-2 no-underline hover:text-text"
              >
                GitHub
              </a>
            </nav>
          </div>
        </div>
        <div className="flex flex-wrap justify-between gap-3 border-t border-line pt-4 text-[13px] text-muted">
          <span>© {YEAR} Strata</span>
          <span>Your file is deleted once the analysis finishes.</span>
        </div>
      </div>
    </footer>
  )
}
