// A number from 1 to 10 with minus and plus buttons: how many hypotheses or models to suggest, at most.

export const MIN_COUNT = 1
export const MAX_COUNT = 10

interface Props {
  label: string
  noun: string
  value: number
  onChange: (value: number) => void
}

export function CountStepper({ label, noun, value, onChange }: Props) {
  const button =
    'flex size-11 items-center justify-center rounded-[10px] border border-line-strong bg-raised text-xl disabled:text-faint disabled:opacity-60'
  return (
    <div className="flex items-center justify-between gap-3 rounded-xl border border-line bg-surface px-4 py-3.5">
      <span className="flex flex-col gap-0.5">
        <span className="text-[15px]">{label}</span>
        <span className="text-xs text-faint">
          {MIN_COUNT} to {MAX_COUNT}
        </span>
      </span>
      <span className="flex items-center gap-1.5">
        <button
          type="button"
          aria-label={`Fewer ${noun}`}
          disabled={value <= MIN_COUNT}
          onClick={() => onChange(Math.max(MIN_COUNT, value - 1))}
          className={button}
        >
          −
        </button>
        <span aria-live="polite" className="min-w-7 text-center text-lg font-semibold tabular-nums">
          {value}
        </span>
        <button
          type="button"
          aria-label={`More ${noun}`}
          disabled={value >= MAX_COUNT}
          onClick={() => onChange(Math.min(MAX_COUNT, value + 1))}
          className={button}
        >
          +
        </button>
      </span>
    </div>
  )
}
