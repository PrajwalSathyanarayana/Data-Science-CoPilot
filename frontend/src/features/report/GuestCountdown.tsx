import { useEffect, useState } from 'react'
import { Link } from 'react-router'

import { timeLeft } from './time'

// A guest's report is deleted 7 days after it started. The box counts down in days, hours and minutes, and offers
// the way to keep it: signing up moves the report to the new account.

const TICK_MS = 30_000

export function GuestCountdown({ expiresAt }: { expiresAt: string }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), TICK_MS)
    return () => clearInterval(timer)
  }, [])
  const left = timeLeft(expiresAt, now)
  const pad = (v: number) => String(v).padStart(2, '0')
  const units = [
    [left.days, 'days'],
    [left.hours, 'hours'],
    [left.minutes, 'minutes'],
  ] as const
  const plural = (v: number, unit: string) => `${v} ${v === 1 ? unit.slice(0, -1) : unit}`

  return (
    <section
      aria-label="Time left on this guest report"
      className="flex flex-wrap items-center justify-between gap-4 rounded-[14px] border border-good-line bg-good-bg px-5 py-4"
    >
      <div className="flex flex-wrap items-center gap-4.5">
        <div aria-hidden="true" className="flex gap-1.5 tabular-nums">
          {units.map(([value, unit]) => (
            <span
              key={unit}
              className="flex min-w-[54px] flex-col items-center rounded-[10px] border border-good-line bg-bg px-1 py-1.5"
            >
              <span className="text-2xl font-bold text-good">{pad(value)}</span>
              <span className="text-[11px] tracking-wider text-muted uppercase">{unit}</span>
            </span>
          ))}
        </div>
        <p className="m-0 max-w-[420px] text-[15px] leading-normal">
          This guest report is deleted in {plural(left.days, 'days')}, {plural(left.hours, 'hours')} and{' '}
          {plural(left.minutes, 'minutes')}. Sign up to keep it: your report moves to your account.
        </p>
      </div>
      <Link
        to="/signin?mode=signup"
        className="inline-flex min-h-11 items-center rounded-[10px] bg-primary px-5 font-semibold text-on-primary no-underline"
      >
        Sign up to keep it
      </Link>
    </section>
  )
}
