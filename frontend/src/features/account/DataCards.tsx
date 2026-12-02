import { useState } from 'react'

import { deleteAccount, downloadMyData } from '@/api/account'
import { ApiError } from '@/api/client'

import { BUTTON } from './buttons'

// The last two cards: "Download your data" (profile and every report, in one file) and "Delete your account"
// (type the username to unlock the button).

const UNEXPECTED = 'Something went wrong on our side. Please try again in a moment.'
const messageOf = (error: unknown) => (error instanceof ApiError ? error.message : UNEXPECTED)

export function DownloadCard({ getToken }: { getToken: () => Promise<string | null> }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function download() {
    setBusy(true)
    setError('')
    try {
      await downloadMyData(await getToken())
    } catch (failure) {
      setError(messageOf(failure))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section
      aria-labelledby="data-title"
      className="flex flex-wrap items-center justify-between gap-3.5 rounded-[14px] border border-line bg-surface px-[22px] py-5"
    >
      <div className="flex max-w-[520px] flex-col gap-1.5">
        <h2 id="data-title" className="m-0 text-lg font-semibold">
          Download your data
        </h2>
        <p className="m-0 text-sm leading-normal text-muted">Your profile and every report, in one file.</p>
        {error && (
          <p role="alert" className="m-0 text-sm text-danger">
            {error}
          </p>
        )}
      </div>
      <button type="button" onClick={() => void download()} disabled={busy} className={BUTTON.secondary}>
        {busy ? 'Preparing...' : 'Download'}
      </button>
    </section>
  )
}

export function DeleteCard({
  username,
  getToken,
  onDeleted,
}: {
  username: string
  getToken: () => Promise<string | null>
  onDeleted: () => void
}) {
  const [typed, setTyped] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const matches = typed.trim().toLowerCase() === username.toLowerCase()

  async function remove() {
    if (!matches) return
    setBusy(true)
    setError('')
    try {
      await deleteAccount(typed.trim(), await getToken())
      onDeleted()
    } catch (failure) {
      setError(messageOf(failure))
      setBusy(false)
    }
  }

  return (
    <section
      aria-labelledby="danger-title"
      className="flex flex-col gap-3.5 rounded-[14px] border border-bad-line bg-bad-bg px-[22px] py-5"
    >
      <h2 id="danger-title" className="m-0 text-lg font-semibold text-bad">
        Delete your account
      </h2>
      <p className="m-0 text-sm leading-relaxed text-text-2">
        Deletes your profile, every report and file, and your sign-in. This can't be undone. We keep only a record that
        reports ran and what they cost, with no link to you.
      </p>
      <label className="flex max-w-[360px] flex-col gap-1.5 text-sm text-text-2">
        Type your username, {username}, to confirm
        <input
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          autoComplete="off"
          className="min-h-11 rounded-[10px] border border-bad-line bg-bg px-3 text-[15px] text-text"
        />
      </label>
      {error && (
        <p role="alert" className="m-0 text-sm text-danger">
          {error}
        </p>
      )}
      <button
        type="button"
        onClick={() => void remove()}
        disabled={!matches || busy}
        className={`inline-flex min-h-11 items-center self-start rounded-[10px] px-[18px] text-[15px] font-semibold ${
          matches ? 'bg-danger text-on-danger' : 'cursor-not-allowed bg-raised text-faint'
        }`}
      >
        {busy ? 'Deleting...' : 'Delete my account'}
      </button>
    </section>
  )
}
