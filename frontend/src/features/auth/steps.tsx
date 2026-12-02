import type { SupabaseClient, User } from '@supabase/supabase-js'
import { useState } from 'react'
import { Link } from 'react-router'

import { passwordChecks, passwordStrength } from '@/lib/passwordRules'

import { authMessage } from './authErrors'
import { FixSummary, FormError, PasswordField, SubmitButton, TextField } from './fields'
import { PasswordRules } from './PasswordRules'
import { createProfile, profileHints, type NewProfile } from './profiles'
import { usernameProblem, useUsernameState } from './useUsername'

// The steps around the sign-in forms: the 6-digit code for accounts with two-step sign-in, finishing an account
// (names and username after Google/Microsoft/GitHub, a password for a guest who signed up), choosing a new
// password from a reset email, and "check your email".

function Heading({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-2">
      <h1 className="m-0 text-[28px] font-bold">{title}</h1>
      {children && <div className="m-0 text-[15px] leading-relaxed text-muted">{children}</div>}
    </div>
  )
}

// --- two-step sign-in ---

export function CodeStep({
  client,
  onDone,
  onBack,
}: {
  client: SupabaseClient
  onDone: () => void
  onBack: () => void
}) {
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function verify(event: React.FormEvent) {
    event.preventDefault()
    if (code.length !== 6) {
      setError('Enter the 6 digits your app shows.')
      return
    }
    setBusy(true)
    setError('')
    const { data, error: listError } = await client.auth.mfa.listFactors()
    const factor = data?.totp.find((f) => f.status === 'verified')
    if (listError || !factor) {
      setBusy(false)
      setError(authMessage(listError))
      return
    }
    const { error: verifyError } = await client.auth.mfa.challengeAndVerify({ factorId: factor.id, code })
    setBusy(false)
    if (verifyError) {
      setError(authMessage(verifyError))
      setCode('')
    } else onDone()
  }

  return (
    <form noValidate onSubmit={(e) => void verify(e)} className="flex flex-col gap-5">
      <Heading title="Enter your sign-in code">
        Two-step sign-in is on for this account. Open your authenticator app and enter the 6-digit code for Strata.
      </Heading>
      <FormError message={error} />
      <TextField
        label="6-digit code"
        autoComplete="one-time-code"
        value={code}
        onChange={(v) => setCode(v.replace(/\D/g, '').slice(0, 6))}
      />
      <SubmitButton busy={busy}>Verify</SubmitButton>
      <button type="button" onClick={onBack} className="min-h-11 text-sm text-link">
        Use a different account
      </button>
    </form>
  )
}

// --- finishing an account ---

interface FinishProps {
  client: SupabaseClient
  user: User
  needsProfile: boolean
  needsPassword: boolean
  needsTerms: boolean
  onDone: () => void
}

export function FinishSetup({ client, user, needsProfile, needsPassword, needsTerms, onDone }: FinishProps) {
  const hints = profileHints(user)
  const [first, setFirst] = useState(hints.first_name)
  const [last, setLast] = useState(hints.last_name)
  const [username, setUsername] = useState(hints.username)
  const [password, setPassword] = useState('')
  const [again, setAgain] = useState('')
  const [agreed, setAgreed] = useState(false)
  const [tried, setTried] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState('')
  const [takenNow, setTakenNow] = useState('') // found taken only when saving
  const nameState = useUsernameState(needsProfile ? username : '')
  const checks = passwordChecks(password, [first, last, username, (user.email ?? '').split('@')[0] ?? ''])

  const errors: Record<string, string | null> = needsProfile
    ? {
        first: first.trim() ? null : 'Enter your first name.',
        last: last.trim() ? null : 'Enter your last name.',
        username:
          takenNow && takenNow === username.trim()
            ? 'That username is taken. Try another.'
            : usernameProblem(username, nameState),
      }
    : {}
  if (needsPassword) {
    errors.password = !password
      ? 'Choose a password.'
      : checks.every((c) => c.ok)
        ? null
        : "The password doesn't meet every rule below."
    errors.again = again === password ? null : "The passwords don't match."
  }
  if (needsTerms) errors.agree = agreed ? null : 'Please confirm you are 18 or older and agree to the Terms.'
  const problems = Object.values(errors).filter(Boolean).length
  const shown = (key: string) => (tried ? (errors[key] ?? undefined) : undefined)

  async function save(event: React.FormEvent) {
    event.preventDefault()
    setTried(true)
    if (problems) return
    setBusy(true)
    setFailure('')
    const data: Record<string, unknown> = {}
    if (needsPassword) data.needs_password = false
    if (needsTerms) data.accepted_terms_at = new Date().toISOString()
    if (needsPassword || needsTerms) {
      const { error } = await client.auth.updateUser({ ...(needsPassword ? { password } : {}), data })
      if (error) {
        setBusy(false)
        setFailure(authMessage(error))
        return
      }
    }
    if (needsProfile) {
      const profile: NewProfile = { first_name: first.trim(), last_name: last.trim(), username: username.trim() }
      const saved = await createProfile(client, user.id, profile)
      if (!saved.ok) {
        setBusy(false)
        if (saved.usernameTaken) setTakenNow(profile.username)
        else setFailure("Your details couldn't be saved. Please try again.")
        return
      }
    }
    setBusy(false)
    onDone()
  }

  return (
    <form noValidate onSubmit={(e) => void save(e)} className="flex flex-col gap-4">
      <Heading title="Finish setting up your account">
        {user.email ? <>Signed in as {user.email}. </> : null}A few details and you're done.
      </Heading>
      {tried && <FixSummary count={problems} />}
      <FormError message={failure} />
      {needsProfile && (
        <>
          <div className="grid gap-4 sm:grid-cols-2">
            <TextField
              label="First name"
              autoComplete="given-name"
              value={first}
              onChange={setFirst}
              error={shown('first')}
            />
            <TextField
              label="Last name"
              autoComplete="family-name"
              value={last}
              onChange={setLast}
              error={shown('last')}
            />
          </div>
          <TextField
            label="Username"
            autoComplete="username"
            value={username}
            onChange={setUsername}
            hint="3 to 30 letters, digits or underscores"
            error={shown('username') ?? (nameState.status === 'unavailable' ? nameState.reason : undefined)}
            status={nameState.status === 'available' ? 'Available' : undefined}
          />
        </>
      )}
      {needsPassword && (
        <>
          <PasswordField
            label="Password"
            autoComplete="new-password"
            value={password}
            onChange={setPassword}
            error={shown('password')}
          />
          <PasswordRules password={password} checks={checks} strength={passwordStrength(password, checks)} />
          <PasswordField
            label="Confirm password"
            autoComplete="new-password"
            value={again}
            onChange={setAgain}
            error={shown('again')}
            status={again && again === password ? 'The passwords match' : undefined}
          />
        </>
      )}
      {needsTerms && (
        <div className="flex flex-col gap-1.5">
          <label className="flex items-start gap-2.5 text-sm">
            <input
              type="checkbox"
              checked={agreed}
              onChange={(e) => setAgreed(e.target.checked)}
              className="mt-0.5 size-4.5 shrink-0"
            />
            <span>
              I'm 18 or older and agree to the <Link to="/legal#terms">Terms</Link> and{' '}
              <Link to="/legal#privacy">Privacy policy</Link>.
            </span>
          </label>
          {shown('agree') && <span className="text-sm text-danger">{shown('agree')}</span>}
        </div>
      )}
      <SubmitButton busy={busy}>Finish</SubmitButton>
    </form>
  )
}

// --- a new password, from a reset email ---

export function NewPassword({ client, onDone }: { client: SupabaseClient; onDone: () => void }) {
  const [password, setPassword] = useState('')
  const [again, setAgain] = useState('')
  const [tried, setTried] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState('')
  const checks = passwordChecks(password, [])
  const errors = {
    password: !password
      ? 'Choose a new password.'
      : checks.every((c) => c.ok)
        ? null
        : "The password doesn't meet every rule below.",
    again: again === password ? null : "The passwords don't match.",
  }
  const problems = Object.values(errors).filter(Boolean).length

  async function save(event: React.FormEvent) {
    event.preventDefault()
    setTried(true)
    if (problems) return
    setBusy(true)
    const { error } = await client.auth.updateUser({ password })
    setBusy(false)
    if (error) setFailure(authMessage(error))
    else onDone()
  }

  return (
    <form noValidate onSubmit={(e) => void save(e)} className="flex flex-col gap-4">
      <Heading title="Choose a new password" />
      {tried && <FixSummary count={problems} />}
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
      <SubmitButton busy={busy}>Save password</SubmitButton>
    </form>
  )
}

// --- check your email ---

const SENT_TEXT = {
  signup: (email: string) => `We sent a confirmation link to ${email}. Open it to finish creating your account.`,
  link: (email: string) =>
    `If ${email} has a Strata account, a sign-in link is on its way. It works once, for one hour.`,
  reset: (email: string) => `If ${email} has a Strata account, a link to choose a new password is on its way.`,
}

export function EmailSentStep({
  kind,
  email,
  onBack,
}: {
  kind: keyof typeof SENT_TEXT
  email: string
  onBack: () => void
}) {
  return (
    <section role="status" className="flex flex-col gap-5">
      <Heading title="Check your email">{SENT_TEXT[kind](email)}</Heading>
      <p className="m-0 text-sm text-faint">Nothing there? Check your spam folder, or wait a minute and try again.</p>
      <button type="button" onClick={onBack} className="min-h-11 w-fit text-sm text-link">
        Back
      </button>
    </section>
  )
}
