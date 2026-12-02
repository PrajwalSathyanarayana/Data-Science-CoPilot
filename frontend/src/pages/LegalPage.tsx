import { useEffect } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'

import { LEGAL_DOCS } from '@/features/legal/documents'
import { LegalBlock } from '@/features/legal/LegalBlocks'

// /legal: the Privacy Policy and the Terms of Service, one tab each. The address says which tab and section is
// open (#privacy, #terms, #terms-4), so the footer, the sign-up box and a shared link all land in the right place.

type Tab = 'privacy' | 'terms'
const TABS: { key: Tab; label: string }[] = [
  { key: 'privacy', label: 'Privacy' },
  { key: 'terms', label: 'Terms' },
]

export function LegalPage() {
  const { hash } = useLocation()
  const navigate = useNavigate()
  const tab: Tab = hash.startsWith('#terms') ? 'terms' : 'privacy'
  const doc = LEGAL_DOCS[tab]

  // A section address scrolls to that section; a tab address to the top of the page
  useEffect(() => {
    const id = hash.slice(1)
    const target = id.includes('-') ? document.getElementById(id) : document.getElementById('main')
    target?.scrollIntoView?.({ block: 'start' })
  }, [hash])

  useEffect(() => {
    const before = document.title
    document.title = `${tab === 'terms' ? 'Terms of Service' : 'Privacy Policy'} - Strata`
    return () => {
      document.title = before
    }
  }, [tab])

  return (
    <div className="mx-auto flex w-full max-w-[820px] flex-col gap-[26px] px-6 pt-12 pb-24">
      <div role="tablist" aria-label="Legal pages" className="flex gap-1.5 border-b border-line">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            id={`tab-${t.key}`}
            aria-selected={tab === t.key}
            aria-controls="legal-panel"
            onClick={() => navigate({ hash: t.key }, { replace: true })}
            className={`-mb-px min-h-11 border-b-2 px-4 text-[15px] font-semibold ${
              tab === t.key ? 'border-primary text-text' : 'border-transparent text-muted hover:text-text'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      <article id="legal-panel" role="tabpanel" aria-labelledby={`tab-${tab}`} className="flex flex-col gap-[26px]">
        <div className="flex flex-col gap-2">
          <h1 className="m-0 text-[32px] font-bold">{doc.title}</h1>
          <p className="m-0 text-sm text-faint">
            Effective date: {doc.effectiveDate} · Contact: <a href={`mailto:${doc.contact}`}>{doc.contact}</a>
          </p>
        </div>

        {doc.intro.map((block, n) => (
          <LegalBlock key={n} block={block} />
        ))}

        <nav
          aria-labelledby="contents-title"
          className="flex flex-col gap-2 rounded-xl border border-line bg-surface px-5 py-4"
        >
          <h2 id="contents-title" className="m-0 text-[15px] font-semibold text-text-2">
            Contents
          </h2>
          <ol className="m-0 grid list-none grid-cols-[repeat(auto-fit,minmax(min(100%,240px),1fr))] gap-x-5 gap-y-0.5 p-0">
            {doc.sections.map((s) => (
              <li key={s.id}>
                <Link to={{ hash: s.id }} className="inline-flex min-h-8 items-center text-sm">
                  {s.heading}
                </Link>
              </li>
            ))}
          </ol>
        </nav>

        {doc.sections.map((s) => (
          <section key={s.id} id={s.id} aria-labelledby={`${s.id}-title`} className="flex scroll-mt-6 flex-col gap-3">
            <h2 id={`${s.id}-title`} className="m-0 text-xl font-semibold">
              {s.heading}
            </h2>
            {s.blocks.map((block, n) => (
              <LegalBlock key={n} block={block} />
            ))}
          </section>
        ))}
      </article>
    </div>
  )
}
