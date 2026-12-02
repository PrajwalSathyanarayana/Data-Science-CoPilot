import type { Usage } from '@/api/analyze'

import { Card, Note } from './parts'

// "Reports left": today and this month, each as "1 of 2" with a bar, and when the count starts again

export function UsageCard({ usage }: { usage: Usage | undefined }) {
  const rows = usage
    ? [
        {
          label: 'Today',
          left: usage.reports_left_today,
          of: usage.reports_per_day,
          bar: 'bg-primary',
          reset: 'Resets at midnight UTC',
        },
        {
          label: 'This month',
          left: usage.reports_left_this_month,
          of: usage.reports_per_month,
          bar: 'bg-band-3',
          reset: 'Resets on the 1st',
        },
      ]
    : []

  return (
    <Card id="usage" title="Reports left">
      {!usage ? (
        <Note>Loading...</Note>
      ) : (
        <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,220px),1fr))] gap-4">
          {rows.map((r) => {
            const left = r.left ?? null
            const of = r.of ?? null
            // While new reports are paused site-wide the server doesn't count, so the numbers show as "-"
            const known = left !== null && of !== null && of > 0
            const share = known ? Math.max(0, Math.min(1, left / of)) : 0
            return (
              <div key={r.label} className="flex flex-col gap-2">
                <span className="text-sm text-muted">{r.label}</span>
                <span className="text-[26px] font-bold tabular-nums">
                  {known ? r.left : '-'}{' '}
                  {known && <span className="text-[15px] font-medium text-muted">of {r.of}</span>}
                </span>
                <span aria-hidden="true" className="block h-2 overflow-hidden rounded-md bg-line">
                  <span className={`block h-full ${r.bar}`} style={{ width: `${share * 100}%` }} />
                </span>
                <span className="text-[13px] text-faint">{r.reset}</span>
              </div>
            )
          })}
        </div>
      )}
      {usage && !usage.can_start && usage.message && <Note>{usage.message}</Note>}
      <p className="m-0 text-[13px] text-faint">Reports that fail because of a problem on our side don't count.</p>
    </Card>
  )
}
