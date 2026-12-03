import type { PublicReport } from '@/api/report'

// What to test next and which models to try. Strata keeps only suggestions that pass its checks against the
// file, so the count may be below what the person asked for; the page says so instead of leaving it a mystery.

type SuggestionSet = NonNullable<PublicReport['suggestions']>

function countLine(got: number, asked: number | null | undefined, noun: string): string | null {
  if (!asked) return null
  return `${got} of the up to ${asked} ${noun} you asked for.`
}

export function Hypotheses({ suggestions }: { suggestions: SuggestionSet }) {
  const counted = countLine(suggestions.hypotheses.length, suggestions.hypotheses_asked, 'hypotheses')
  return (
    <section aria-labelledby="hyp-title" className="flex scroll-mt-20 flex-col gap-3.5" id="hypotheses">
      <div className="flex flex-col gap-1.5">
        <h2 id="hyp-title" className="m-0 text-[22px] font-bold">
          Hypotheses to test
        </h2>
        <p className="m-0 text-sm text-muted">
          {counted && `${counted} `}Ideas the findings point to. They aren't proven yet: each comes with a way to check
          it.
        </p>
      </div>
      {suggestions.hypotheses.length === 0 ? (
        <p className="m-0 text-[15px] text-muted">None passed the checks against your data this time.</p>
      ) : (
        <ol className="m-0 flex list-none flex-col gap-2.5 p-0">
          {suggestions.hypotheses.map((h) => (
            <li key={h.number} className="flex gap-3.5 rounded-xl border border-line bg-surface px-4.5 py-4">
              <span className="min-w-5 text-[15px] font-bold text-band-3-ink">{h.number}</span>
              <span className="flex flex-col gap-1.5">
                <span className="text-base leading-snug font-semibold">{h.statement}</span>
                <span className="text-sm leading-relaxed text-muted">
                  <strong className="font-semibold text-text-2">How to check:</strong> {h.how_to_check}
                </span>
              </span>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

const READINESS_TITLES = {
  not_ready: 'Not ready for a model',
  cautions: 'Ready, with cautions',
  ready: 'Before you train a model',
}

export function Models({ suggestions }: { suggestions: SuggestionSet }) {
  const groups = suggestions.section === 'groups'
  const notes = [...suggestions.readiness.reasons, ...suggestions.readiness.cautions]
  if (suggestions.models.length === 0 && notes.length === 0 && !suggestions.choose_target_hint) return null
  const counted = countLine(suggestions.models.length, suggestions.models_asked, groups ? 'methods' : 'models')

  return (
    <section aria-labelledby="models-title" className="flex scroll-mt-20 flex-col gap-3.5" id="models">
      <div className="flex flex-col gap-1.5">
        <h2 id="models-title" className="m-0 text-[22px] font-bold">
          {groups ? 'Ways to find groups' : 'Models to try'}
        </h2>
        <p className="m-0 text-sm text-muted">{counted && `${counted} `}All from scikit-learn's own list.</p>
      </div>
      {notes.length > 0 && (
        <div className="flex flex-col gap-2 rounded-xl border border-warn-line bg-warn-bg px-4.5 py-3.5">
          <span className="text-[15px] font-semibold text-warn">{READINESS_TITLES[suggestions.readiness.level]}</span>
          <ul className="m-0 flex flex-col gap-1 pl-5 text-sm leading-relaxed text-text">
            {notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </div>
      )}
      {suggestions.models.length > 0 && (
        <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,300px),1fr))] gap-3">
          {suggestions.models.map((m) => (
            <article
              key={m.number}
              className="flex flex-col gap-2 rounded-xl border border-line bg-surface px-4.5 py-4"
            >
              <span className="flex flex-wrap items-center gap-2">
                <span className="text-[17px] font-semibold">{m.display_name}</span>
                {m.number === 1 && (
                  <span className="rounded-full bg-good-bg px-2 py-0.5 text-xs font-semibold text-good">
                    Start here
                  </span>
                )}
              </span>
              <span className="font-mono text-[13px] text-faint">{m.class_name}</span>
              <span className="text-sm leading-relaxed text-text-2">{m.why}</span>
            </article>
          ))}
        </div>
      )}
      {suggestions.choose_target_hint && (
        <p className="m-0 text-sm text-muted">Choose a column to predict and run it again to get model suggestions.</p>
      )}
    </section>
  )
}
