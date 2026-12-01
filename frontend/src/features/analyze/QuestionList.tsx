import type { FileQuestion } from '@/api/schemas'

// Only the questions this file needs (day/month order when the dates can't tell; which unit to keep). Each answer
// maps to one setting the server understands.

function optionLabel(question: FileQuestion, option: string): string {
  if (question.kind === 'date_order') {
    return option === 'day_first' ? 'Day/month (31/12)' : 'Month/day (12/31)'
  }
  return option
}

interface Props {
  questions: FileQuestion[]
  answers: Record<string, string> // setting -> chosen option
  onAnswer: (setting: string, option: string) => void
}

export function QuestionList({ questions, answers, onAnswer }: Props) {
  return (
    <section aria-labelledby="q-title" className="flex flex-col gap-3.5">
      <h2 id="q-title" className="m-0 text-xl font-semibold">
        Questions about your file
      </h2>
      {questions.length === 0 && (
        <p className="m-0 rounded-xl border border-line bg-surface px-4 py-3.5 text-[15px] text-muted">
          None. The dates and units in this file are clear, so there is nothing to answer.
        </p>
      )}
      {questions.map((q) => (
        <fieldset key={q.setting} className="m-0 flex flex-col gap-3 rounded-xl border border-line bg-surface p-4">
          <legend className="px-1.5 text-[13px] text-faint">{q.columns.join(', ')}</legend>
          <p className="m-0 text-[15px] leading-normal">{q.prompt}</p>
          <div className="flex flex-wrap gap-2">
            {q.options.map((option) => {
              const on = answers[q.setting] === option
              return (
                <button
                  key={option}
                  type="button"
                  aria-pressed={on}
                  onClick={() => onAnswer(q.setting, option)}
                  className={`min-h-11 rounded-[10px] border px-4 text-[15px] ${
                    on ? 'border-primary bg-good-bg' : 'border-line-strong bg-raised'
                  }`}
                >
                  {optionLabel(q, option)}
                </button>
              )
            })}
          </div>
        </fieldset>
      ))}
    </section>
  )
}
