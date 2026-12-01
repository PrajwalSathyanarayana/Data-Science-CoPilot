import { Link } from 'react-router'

// Shown in place of the Analyse button when a limit stops a new report, with the server's own message and the
// next step that helps: signing up (guests) or the reports already made (everyone else).

const TITLES: Record<string, string> = {
  guest_used: 'Your free report is used',
  network_guests: 'Too many free reports from your network',
  daily: "Today's reports are used",
  monthly: "This month's reports are used",
  site_paused: 'New analyses are paused',
}
const SIGN_UP_REASONS = new Set(['guest_used', 'network_guests'])

export function LimitNotice({ message, reason }: { message: string; reason: string | null }) {
  const signUp = reason !== null && SIGN_UP_REASONS.has(reason)
  return (
    <div
      role="status"
      className="flex flex-wrap items-center justify-between gap-4 rounded-[14px] border border-warn-line bg-warn-bg px-5 py-4.5"
    >
      <div className="flex max-w-[560px] items-start gap-3">
        <svg
          width="22"
          height="22"
          viewBox="0 0 24 24"
          fill="none"
          stroke="var(--warn)"
          strokeWidth="1.8"
          strokeLinecap="round"
          aria-hidden="true"
          className="mt-px shrink-0"
        >
          <circle cx="12" cy="12" r="9" />
          <path d="M12 7v5l3 2" />
        </svg>
        <span className="flex flex-col gap-1">
          <span className="font-semibold text-warn">
            {(reason && TITLES[reason]) || 'A new report can’t start right now'}
          </span>
          <span className="text-[15px] leading-normal text-text">{message}</span>
        </span>
      </div>
      <Link
        to={signUp ? '/signin?mode=signup' : '/reports'}
        className="inline-flex min-h-11 items-center rounded-[10px] bg-primary px-5 text-[15px] font-semibold text-on-primary no-underline"
      >
        {signUp ? 'Sign up' : 'My reports'}
      </Link>
    </div>
  )
}
