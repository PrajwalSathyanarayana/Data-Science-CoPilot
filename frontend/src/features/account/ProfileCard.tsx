import type { SupabaseClient } from '@supabase/supabase-js'
import { useState } from 'react'

import { FormError, TextField } from '@/features/auth/fields'
import { updateProfile, type Profile } from '@/features/auth/profiles'
import { usernameProblem, useUsernameState } from '@/features/auth/useUsername'

import { BUTTON } from './buttons'
import { Card, Note } from './parts'

// "Profile": names and username, shown as a list with an Edit button; editing turns them into boxes with
// Save changes and Cancel. The username is checked as it is typed, like on the sign-up form.

const FIELDS = [
  { key: 'first_name', label: 'First name', autoComplete: 'given-name' },
  { key: 'last_name', label: 'Last name', autoComplete: 'family-name' },
  { key: 'username', label: 'Username', autoComplete: 'username' },
] as const

type Draft = Pick<Profile, 'first_name' | 'last_name' | 'username'>

export function ProfileCard({
  client,
  profile,
  email,
  onSaved,
}: {
  client: SupabaseClient
  profile: Profile
  email: string
  onSaved: (profile: Profile, message: string) => void
}) {
  const [draft, setDraft] = useState<Draft | null>(null)
  const [tried, setTried] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState('')
  const usernameState = useUsernameState(draft?.username ?? '', profile.username)

  const errors = draft
    ? {
        first_name: draft.first_name.trim() ? null : 'Enter your first name.',
        last_name: draft.last_name.trim() ? null : 'Enter your last name.',
        username:
          draft.username.trim().toLowerCase() === profile.username.toLowerCase()
            ? null
            : usernameProblem(draft.username, usernameState),
      }
    : null

  function startEdit() {
    setDraft({ first_name: profile.first_name, last_name: profile.last_name, username: profile.username })
    setTried(false)
    setFailure('')
  }

  async function save() {
    if (!draft || !errors) return
    setTried(true)
    if (Object.values(errors).some(Boolean)) return
    const next = {
      first_name: draft.first_name.trim(),
      last_name: draft.last_name.trim(),
      username: draft.username.trim(),
    }
    setBusy(true)
    const result = await updateProfile(client, profile.id, next).catch(() => ({ ok: false, usernameTaken: false }))
    setBusy(false)
    if (result.ok) {
      setDraft(null)
      onSaved({ ...profile, ...next }, 'Profile saved')
    } else {
      setFailure(
        result.usernameTaken
          ? 'That username was just taken. Try another.'
          : "We couldn't save your profile. Please try again.",
      )
    }
  }

  const editButton = !draft && (
    <button type="button" onClick={startEdit} className={BUTTON.secondary}>
      <svg
        width="16"
        height="16"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d="M4 20h4L19 9l-4-4L4 16v4z" />
        <path d="M14 6l4 4" />
      </svg>
      Edit
    </button>
  )

  return (
    <Card id="profile" title="Profile" action={editButton}>
      {!draft ? (
        <dl className="m-0 grid grid-cols-[repeat(auto-fit,minmax(min(100%,200px),1fr))] gap-3.5">
          {FIELDS.map((f) => (
            <div key={f.key} className="flex flex-col gap-1">
              <dt className="text-[13px] text-faint">{f.label}</dt>
              <dd className="m-0 text-base font-medium">{profile[f.key]}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <>
          <FormError message={failure} />
          <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,200px),1fr))] gap-3.5">
            {FIELDS.map((f) => (
              <TextField
                key={f.key}
                label={f.label}
                autoComplete={f.autoComplete}
                value={draft[f.key]}
                onChange={(value) => setDraft({ ...draft, [f.key]: value })}
                error={
                  tried || (f.key === 'username' && usernameState.status === 'unavailable')
                    ? (errors?.[f.key] ?? undefined)
                    : undefined
                }
                status={
                  f.key === 'username' && usernameState.status === 'available' && !errors?.username
                    ? 'Available'
                    : undefined
                }
              />
            ))}
          </div>
          <p className="m-0 text-[13px] text-faint">
            Usernames: 3 to 30 letters, digits or underscores, and not already taken.
          </p>
          <div className="flex flex-wrap gap-2.5">
            <button type="button" onClick={() => void save()} disabled={busy} className={BUTTON.primary}>
              {busy ? 'Saving...' : 'Save changes'}
            </button>
            <button type="button" onClick={() => setDraft(null)} disabled={busy} className={BUTTON.plain}>
              Cancel
            </button>
          </div>
        </>
      )}
      <Note>Signed in with {email}</Note>
    </Card>
  )
}
