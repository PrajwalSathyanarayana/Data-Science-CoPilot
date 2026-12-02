import type { ReactNode } from 'react'

// The building blocks every card on the account page shares: the card itself and a short note.

export function Card({
  id,
  title,
  action,
  danger = false,
  children,
}: {
  id: string
  title: string
  action?: ReactNode // e.g. the Edit button or the On / Off badge, on the right of the title
  danger?: boolean
  children: ReactNode
}) {
  return (
    <section
      aria-labelledby={`${id}-title`}
      className={`flex flex-col gap-4 rounded-[14px] border px-[22px] py-5 ${
        danger ? 'border-bad-line bg-bad-bg' : 'border-line bg-surface'
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id={`${id}-title`} className={`m-0 text-lg font-semibold ${danger ? 'text-bad' : ''}`}>
          {title}
        </h2>
        {action}
      </div>
      {children}
    </section>
  )
}

// A short note under a part of a card: grey, or green for something that worked
export function Note({ children, good = false }: { children: ReactNode; good?: boolean }) {
  return <p className={`m-0 text-sm ${good ? 'text-good' : 'text-muted'}`}>{children}</p>
}
