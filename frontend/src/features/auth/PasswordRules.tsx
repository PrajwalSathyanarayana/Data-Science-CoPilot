import { STRENGTH_LABELS, type PasswordCheck } from '@/lib/passwordRules'

// The live checklist and strength meter under a new password

const METER = ['bg-danger', 'bg-warn', 'bg-primary', 'bg-primary']

export function PasswordRules({
  password,
  checks,
  strength,
}: {
  password: string
  checks: PasswordCheck[]
  strength: number
}) {
  return (
    <div className="flex flex-col gap-2.5 rounded-xl border border-line bg-surface-2 p-3.5">
      <div className="flex items-center gap-3">
        <div aria-hidden="true" className="flex flex-1 gap-1.5">
          {[0, 1, 2, 3].map((n) => (
            <span key={n} className={`h-1.5 flex-1 rounded-full ${n < strength ? METER[strength - 1] : 'bg-line'}`} />
          ))}
        </div>
        <span aria-live="polite" className="min-w-16 text-right text-[13px] font-medium text-text-2">
          {STRENGTH_LABELS[strength]}
        </span>
      </div>
      <ul className="m-0 flex list-none flex-col gap-1 p-0 text-[13px]">
        {checks.map((c) => (
          <li key={c.key} className={!password ? 'text-faint' : c.ok ? 'text-good' : 'text-danger'}>
            <span aria-hidden="true" className="inline-block w-4">
              {!password ? '·' : c.ok ? '✓' : '✗'}
            </span>
            {c.text}
            <span className="sr-only">{!password ? '' : c.ok ? ' (met)' : ' (not met)'}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}
