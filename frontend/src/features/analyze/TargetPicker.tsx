import type { TargetVerdict } from '@/api/schemas'

// "What should the report try to predict?": Strata's suggestion first, then every column with the file check's
// verdict. Columns that can't be predicted are shown with the reason, not hidden.

const BADGE = {
  ok: 'bg-good-bg text-good',
  warning: 'bg-warn-bg text-warn',
  blocked: 'bg-line text-text-2',
} as const

export const AUTO = '' // "Let Strata suggest one"

interface Props {
  targets: TargetVerdict[]
  value: string
  onChange: (column: string) => void
}

export function TargetPicker({ targets, value, onChange }: Props) {
  const options = [
    {
      key: AUTO,
      label: 'Let Strata suggest one',
      level: 'ok' as const,
      badge: 'Recommended',
      reason: 'Strata picks the most useful column, or none if nothing fits.',
      warning: null as string | null,
    },
    ...targets.map((t) => ({
      key: t.column,
      label: t.column,
      level: t.level,
      badge: t.level === 'blocked' ? "Can't be predicted" : (t.problem_type ?? ''),
      reason: t.reason,
      warning: t.warnings[0] ?? null,
    })),
  ]

  return (
    <fieldset className="m-0 flex flex-col gap-3.5 border-0 p-0">
      <legend className="mb-3.5 flex flex-col gap-1.5 p-0">
        <span className="text-xl font-semibold">What should the report try to predict?</span>
        <span className="text-[15px] text-muted">
          Optional. Strata checked each column; ones it can't predict are explained, not hidden.
        </span>
      </legend>
      <div className="flex flex-col gap-2">
        {options.map((o) => {
          const blocked = o.level === 'blocked'
          const checked = value === o.key
          return (
            <label
              key={o.key || 'auto'}
              className={`flex min-h-11 items-start gap-3.5 rounded-xl border px-4 py-3.5 ${
                checked ? 'border-primary bg-good-bg' : 'border-line bg-surface'
              } ${blocked ? 'cursor-not-allowed opacity-75' : 'cursor-pointer'}`}
            >
              <input
                type="radio"
                name="target"
                value={o.key}
                checked={checked}
                disabled={blocked}
                onChange={() => onChange(o.key)}
                className="mt-1 size-4 shrink-0 accent-[var(--primary)]"
              />
              <span className="flex flex-1 flex-col gap-1">
                <span className="flex flex-wrap items-center gap-2.5">
                  <span className="font-semibold">{o.label}</span>
                  {o.badge && (
                    <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${BADGE[o.level]}`}>
                      {o.badge}
                    </span>
                  )}
                </span>
                <span className="text-sm text-muted">{o.reason}</span>
                {o.warning && <span className="text-sm text-warn">{o.warning}</span>}
              </span>
            </label>
          )
        })}
      </div>
    </fieldset>
  )
}
