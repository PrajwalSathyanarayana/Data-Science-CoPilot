import type { Provider, SupabaseClient, UserIdentity } from '@supabase/supabase-js'
import { useEffect, useState } from 'react'

import { authMessage } from '@/features/auth/authErrors'
import { FormError, PasswordField, TextField } from '@/features/auth/fields'
import { PasswordRules } from '@/features/auth/PasswordRules'
import { emailProblem, passwordChecks, passwordStrength } from '@/lib/passwordRules'

import { BUTTON } from './buttons'
import { Card, Note } from './parts'

// "Sign-in and security": change email (confirmed by a link), change or add a password, the Google and GitHub
// sign-ins linked to the account (the last way to sign in can't be removed), and signing out on every device.

const PROVIDERS: { id: Provider; label: string }[] = [
  { id: 'google', label: 'Google' },
  { id: 'github', label: 'GitHub' },
]

function Row({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-3 border-t border-line pt-4 first:border-t-0 first:pt-0">
      <h3 className="m-0 text-[15px] font-semibold">{title}</h3>
      {children}
    </div>
  )
}

// --- email ---

function EmailRow({ client, email }: { client: SupabaseClient; email: string }) {
  const [draft, setDraft] = useState<string | null>(null)
  const [tried, setTried] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState('')
  const [sentTo, setSentTo] = useState('')
  const problem =
    draft === null
      ? null
      : (emailProblem(draft, true) ??
        (draft.trim().toLowerCase() === email.toLowerCase() ? 'That is already your email.' : null))

  async function send() {
    setTried(true)
    if (draft === null || problem) return
    setBusy(true)
    const next = draft.trim()
    const { error } = await client.auth.updateUser(
      { email: next },
      { emailRedirectTo: new URL('/account', window.location.origin).toString() },
    )
    setBusy(false)
    if (error) {
      setFailure(authMessage(error))
    } else {
      setDraft(null)
      setSentTo(next)
    }
  }

  return (
    <Row title="Email">
      {draft === null ? (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="text-[15px] text-text-2">{email}</span>
          <button
            type="button"
            onClick={() => {
              setDraft('')
              setTried(false)
              setFailure('')
              setSentTo('')
            }}
            className={BUTTON.secondary}
          >
            Change email
          </button>
        </div>
      ) : (
        <div className="flex max-w-[420px] flex-col gap-3">
          <FormError message={failure} />
          <TextField
            label="New email"
            type="email"
            autoComplete="email"
            value={draft}
            onChange={setDraft}
            error={tried ? (problem ?? undefined) : undefined}
          />
          <div className="flex flex-wrap gap-2.5">
            <button type="button" onClick={() => void send()} disabled={busy} className={BUTTON.primary}>
              {busy ? 'Sending...' : 'Send confirmation link'}
            </button>
            <button type="button" onClick={() => setDraft(null)} disabled={busy} className={BUTTON.plain}>
              Cancel
            </button>
          </div>
        </div>
      )}
      {sentTo && (
        <Note good>
          We sent a confirmation link to {sentTo}. Your email changes once you open it (if a link also arrives at{' '}
          {email}, open that one too).
        </Note>
      )}
    </Row>
  )
}

// --- password ---

function PasswordRow({
  client,
  hasPassword,
  personal,
  onSaved,
}: {
  client: SupabaseClient
  hasPassword: boolean
  personal: string[] // names, username and the email's first part: never inside the password
  onSaved: (message: string) => void
}) {
  const [open, setOpen] = useState(false)
  const [password, setPassword] = useState('')
  const [again, setAgain] = useState('')
  const [tried, setTried] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState('')
  const checks = passwordChecks(password, personal)
  const errors = {
    password: !password
      ? 'Choose a password.'
      : checks.every((c) => c.ok)
        ? null
        : "The password doesn't meet every rule below.",
    again: again === password ? null : "The passwords don't match.",
  }

  function close() {
    setOpen(false)
    setPassword('')
    setAgain('')
    setTried(false)
    setFailure('')
  }

  async function save() {
    setTried(true)
    if (errors.password || errors.again) return
    setBusy(true)
    const { error } = await client.auth.updateUser({ password })
    setBusy(false)
    if (error) {
      setFailure(authMessage(error))
    } else {
      close()
      onSaved(hasPassword ? 'Password changed' : 'Password added')
    }
  }

  const label = hasPassword ? 'Change password' : 'Add a password'
  return (
    <Row title="Password">
      {!open ? (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="text-[15px] text-text-2">
            {hasPassword
              ? 'You can sign in with your email and password.'
              : 'You sign in with Google, GitHub or an email link.'}
          </span>
          <button type="button" onClick={() => setOpen(true)} className={BUTTON.secondary}>
            {label}
          </button>
        </div>
      ) : (
        <div className="flex max-w-[420px] flex-col gap-3">
          <FormError message={failure} />
          <PasswordField
            label="New password"
            autoComplete="new-password"
            value={password}
            onChange={setPassword}
            error={tried ? (errors.password ?? undefined) : undefined}
          />
          <PasswordRules password={password} checks={checks} strength={passwordStrength(password, checks)} />
          <PasswordField
            label="Confirm new password"
            autoComplete="new-password"
            value={again}
            onChange={setAgain}
            error={tried ? (errors.again ?? undefined) : undefined}
          />
          <div className="flex flex-wrap gap-2.5">
            <button type="button" onClick={() => void save()} disabled={busy} className={BUTTON.primary}>
              {busy ? 'Saving...' : 'Save password'}
            </button>
            <button type="button" onClick={close} disabled={busy} className={BUTTON.plain}>
              Cancel
            </button>
          </div>
        </div>
      )}
    </Row>
  )
}

// --- linked sign-ins ---

function LinkedRow({
  client,
  identities,
  onChanged,
}: {
  client: SupabaseClient
  identities: UserIdentity[]
  onChanged: (message: string) => void
}) {
  const [busy, setBusy] = useState<Provider | null>(null)
  const [failure, setFailure] = useState('')
  // The email sign-in counts as a way in; the last way in can't be removed
  const onlyOne = identities.length <= 1

  async function link(provider: Provider) {
    setBusy(provider)
    setFailure('')
    const { error } = await client.auth.linkIdentity({
      provider,
      options: { redirectTo: new URL('/account', window.location.origin).toString() },
    })
    // On success the browser is already leaving for the provider's page
    if (error) {
      setFailure(authMessage(error))
      setBusy(null)
    }
  }

  async function unlink(identity: UserIdentity, label: string) {
    setBusy(identity.provider as Provider)
    setFailure('')
    const { error } = await client.auth.unlinkIdentity(identity)
    setBusy(null)
    if (error) setFailure(authMessage(error))
    else onChanged(`${label} sign-in removed`)
  }

  return (
    <Row title="Linked sign-ins">
      <FormError message={failure} />
      <ul className="m-0 flex list-none flex-col gap-2.5 p-0">
        {PROVIDERS.map((p) => {
          const identity = identities.find((i) => i.provider === p.id)
          const linkedEmail = identity?.identity_data?.email
          return (
            <li key={p.id} className="flex flex-wrap items-center justify-between gap-3">
              <span className="flex flex-col gap-0.5">
                <span className="text-[15px] font-medium">{p.label}</span>
                <span className="text-[13px] text-faint">
                  {identity ? `Linked${typeof linkedEmail === 'string' ? `: ${linkedEmail}` : ''}` : 'Not linked'}
                </span>
              </span>
              {identity ? (
                <button
                  type="button"
                  onClick={() => void unlink(identity, p.label)}
                  disabled={busy !== null || onlyOne}
                  title={onlyOne ? "This is your only way to sign in, so it can't be removed." : undefined}
                  className={BUTTON.plain}
                >
                  {busy === p.id ? 'Removing...' : 'Remove'}
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => void link(p.id)}
                  disabled={busy !== null}
                  className={BUTTON.secondary}
                >
                  {busy === p.id ? 'Opening...' : `Link ${p.label}`}
                </button>
              )}
            </li>
          )
        })}
      </ul>
      {onlyOne && identities.some((i) => i.provider !== 'email') && (
        <Note>Add a password or link another sign-in before removing this one.</Note>
      )}
    </Row>
  )
}

// --- the card ---

export function SecurityCard({
  client,
  email,
  personal,
  onDone,
  onSignedOut,
}: {
  client: SupabaseClient
  email: string
  personal: string[]
  onDone: (message: string) => void
  onSignedOut: () => void
}) {
  const [identities, setIdentities] = useState<UserIdentity[] | null>(null)
  const [version, setVersion] = useState(0)
  const [signingOut, setSigningOut] = useState(false)

  useEffect(() => {
    let active = true
    void client.auth.getUserIdentities().then(({ data }) => {
      if (active) setIdentities(data?.identities ?? [])
    })
    return () => {
      active = false
    }
  }, [client, version])

  function changed(message: string) {
    setVersion((v) => v + 1)
    onDone(message)
  }

  async function signOutEverywhere() {
    setSigningOut(true)
    await client.auth.signOut({ scope: 'global' })
    onSignedOut()
  }

  const hasPassword = identities?.some((i) => i.provider === 'email') ?? true
  return (
    <Card id="security" title="Sign-in and security">
      <div className="flex flex-col gap-4">
        <EmailRow client={client} email={email} />
        <PasswordRow client={client} hasPassword={hasPassword} personal={personal} onSaved={changed} />
        {identities === null ? (
          <Note>Loading your sign-ins...</Note>
        ) : (
          <LinkedRow client={client} identities={identities} onChanged={changed} />
        )}
        <Row title="Sign out everywhere">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="max-w-[460px] text-[15px] text-text-2">
              Signs you out on every device and browser, including this one.
            </span>
            <button
              type="button"
              onClick={() => void signOutEverywhere()}
              disabled={signingOut}
              className={BUTTON.plain}
            >
              {signingOut ? 'Signing out...' : 'Sign out everywhere'}
            </button>
          </div>
        </Row>
      </div>
    </Card>
  )
}
