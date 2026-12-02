import { useId, useState } from 'react'

// The form boxes the sign-in pages share: text and email boxes, and a password box with a show/hide button. An
// error is shown under the box and marks it invalid for screen readers.

interface TextProps {
  label: string
  value: string
  onChange: (value: string) => void
  type?: 'text' | 'email'
  autoComplete?: string
  hint?: string
  error?: string
  status?: string // good news, e.g. "Available", shown when there is no error
}

const box = (error?: string) =>
  `min-h-12 w-full rounded-[10px] border bg-bg px-3.5 text-base ${error ? 'border-danger' : 'border-line-strong'}`

export function TextField({ label, value, onChange, type = 'text', autoComplete, hint, error, status }: TextProps) {
  const id = useId()
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <input
        id={id}
        type={type}
        autoComplete={autoComplete}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-invalid={error ? true : undefined}
        aria-describedby={error || status || hint ? `${id}-note` : undefined}
        className={box(error)}
      />
      {(error || status || hint) && (
        <span
          id={`${id}-note`}
          className={error ? 'text-sm text-danger' : status ? 'text-sm text-good' : 'text-[13px] text-faint'}
        >
          {error || status || hint}
        </span>
      )}
    </div>
  )
}

interface PasswordProps {
  label: string
  value: string
  onChange: (value: string) => void
  autoComplete: 'current-password' | 'new-password'
  error?: string
  status?: string // e.g. "The passwords match"
}

export function PasswordField({ label, value, onChange, autoComplete, error, status }: PasswordProps) {
  const id = useId()
  const [shown, setShown] = useState(false)
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <div className="relative">
        <input
          id={id}
          type={shown ? 'text' : 'password'}
          autoComplete={autoComplete}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          aria-invalid={error ? true : undefined}
          aria-describedby={error || status ? `${id}-note` : undefined}
          className={`${box(error)} pr-12`}
        />
        <button
          type="button"
          onClick={() => setShown((s) => !s)}
          aria-label={`${shown ? 'Hide' : 'Show'} ${label.toLowerCase()}`}
          aria-pressed={shown}
          className="absolute top-1/2 right-1.5 flex size-10 -translate-y-1/2 items-center justify-center rounded-lg text-muted hover:text-text"
        >
          <svg
            width="22"
            height="22"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.7"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" />
            <circle cx="12" cy="12" r="3" />
            {shown && <path d="M4 4l16 16" />}
          </svg>
        </button>
      </div>
      {(error || status) && (
        <span id={`${id}-note`} className={error ? 'text-sm text-danger' : 'text-sm text-good'}>
          {error || status}
        </span>
      )}
    </div>
  )
}

// "Please fix 2 things below", shown when a form is sent with problems; nothing is sent
export function FixSummary({ count }: { count: number }) {
  if (count === 0) return null
  return (
    <div role="alert" className="rounded-xl border border-bad-line bg-bad-bg px-4 py-3 text-[15px] text-bad">
      Please fix {count === 1 ? '1 thing' : `${count} things`} below.
    </div>
  )
}

// A message from the sign-in service after sending, e.g. a wrong password
export function FormError({ message }: { message: string }) {
  if (!message) return null
  return (
    <div role="alert" className="rounded-xl border border-bad-line bg-bad-bg px-4 py-3 text-[15px] text-bad">
      {message}
    </div>
  )
}

export function SubmitButton({ busy, children }: { busy: boolean; children: string }) {
  return (
    <button
      type="submit"
      disabled={busy}
      className="min-h-12 rounded-[10px] bg-primary px-5 text-base font-semibold text-on-primary disabled:opacity-60"
    >
      {busy ? 'Please wait...' : children}
    </button>
  )
}
