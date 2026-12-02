import type { SupabaseClient } from '@supabase/supabase-js'
import { useRef, useState } from 'react'
import { Link } from 'react-router'

import { emailProblem, passwordChecks, passwordStrength } from '@/lib/passwordRules'

import { authMessage } from './authErrors'
import { BotCheck, type BotCheckHandle } from './BotCheck'
import { FixSummary, FormError, PasswordField, SubmitButton, TextField } from './fields'
import { PasswordRules } from './PasswordRules'
import { usernameProblem, useUsernameState } from './useUsername'

// Create an account: names, username, email, password (twice) and the 18+ and Terms box. Every field is checked
// on the page first ("Please fix 2 things below"); nothing is sent until all pass.
//
// A guest keeps their session: the email is added to it and confirmed, and the password is chosen after that,
// so their report stays theirs. Everyone else gets a confirmation email; the profile is saved once they're back.

interface Props {
  client: SupabaseClient
  guest: boolean
  returnTo: (path: string) => string
  onSignedUp: () => void // already signed in (when Supabase doesn't ask to confirm the email)
  onEmailSent: (email: string) => void
}

export function SignUpForm({ client, guest, returnTo, onSignedUp, onEmailSent }: Props) {
  const [first, setFirst] = useState('')
  const [last, setLast] = useState('')
  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [again, setAgain] = useState('')
  const [agreed, setAgreed] = useState(false)
  const [tried, setTried] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState('')
  const [captcha, setCaptcha] = useState<string | null>(null)
  const botCheck = useRef<BotCheckHandle>(null)
  const nameState = useUsernameState(username)

  const checks = passwordChecks(password, [first, last, username, email.split('@')[0] ?? ''])
  const errors: Record<string, string | null> = {
    first: first.trim() ? null : 'Enter your first name.',
    last: last.trim() ? null : 'Enter your last name.',
    username: usernameProblem(username, nameState),
    email: emailProblem(email, true),
    password: guest
      ? null
      : !password
        ? 'Enter a password.'
        : checks.every((c) => c.ok)
          ? null
          : "The password doesn't meet every rule below.",
    again: guest
      ? null
      : !again
        ? 'Type the password again.'
        : again !== password
          ? "The passwords don't match."
          : null,
    agree: agreed ? null : 'Please confirm you are 18 or older and agree to the Terms.',
  }
  const problems = Object.values(errors).filter(Boolean).length
  const shown = (key: string) => (tried ? (errors[key] ?? undefined) : undefined)

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    setTried(true)
    if (problems) return
    if (import.meta.env.VITE_TURNSTILE_SITE_KEY && !captcha && !guest) {
      setFailure('The bot check is still running. Please try again in a moment.')
      return
    }
    setBusy(true)
    setFailure('')
    const details = {
      first_name: first.trim(),
      last_name: last.trim(),
      username: username.trim(),
      accepted_terms_at: new Date().toISOString(),
    }
    const finish = returnTo('/signin?finish=1')
    if (guest) {
      const { error } = await client.auth.updateUser(
        { email: email.trim(), data: { ...details, needs_password: true } },
        { emailRedirectTo: finish },
      )
      setBusy(false)
      if (error) setFailure(authMessage(error))
      else onEmailSent(email.trim())
      return
    }
    const { data, error } = await client.auth.signUp({
      email: email.trim(),
      password,
      options: { data: details, emailRedirectTo: finish, captchaToken: captcha ?? undefined },
    })
    botCheck.current?.reset()
    setBusy(false)
    if (error) setFailure(authMessage(error))
    else if (data.session) onSignedUp()
    // Also when the email already has an account: Supabase answers the same way, so nobody can find out
    else onEmailSent(email.trim())
  }

  const usernameStatus =
    nameState.status === 'available' ? 'Available' : nameState.status === 'checking' ? 'Checking...' : undefined

  return (
    <form noValidate onSubmit={(e) => void submit(e)} className="flex flex-col gap-4">
      {tried && <FixSummary count={problems} />}
      <FormError message={failure} />
      {guest && (
        <p className="m-0 rounded-xl border border-good-line bg-good-bg px-4 py-3 text-sm text-text">
          Your guest report moves to your new account. You'll choose a password after confirming your email.
        </p>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          label="First name"
          autoComplete="given-name"
          value={first}
          onChange={setFirst}
          error={shown('first')}
        />
        <TextField label="Last name" autoComplete="family-name" value={last} onChange={setLast} error={shown('last')} />
      </div>
      <TextField
        label="Username"
        autoComplete="username"
        value={username}
        onChange={setUsername}
        hint="3 to 30 letters, digits or underscores"
        error={shown('username') ?? (nameState.status === 'unavailable' ? nameState.reason : undefined)}
        status={usernameStatus}
      />
      <TextField
        label="Email"
        type="email"
        autoComplete="email"
        value={email}
        onChange={setEmail}
        error={shown('email')}
      />
      {!guest && (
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
      <div className="flex flex-col gap-1.5">
        <label className="flex items-start gap-2.5 text-sm">
          <input
            type="checkbox"
            checked={agreed}
            onChange={(e) => setAgreed(e.target.checked)}
            aria-invalid={shown('agree') ? true : undefined}
            className="mt-0.5 size-4.5 shrink-0"
          />
          <span>
            I'm 18 or older and agree to the <Link to="/legal#terms">Terms</Link> and{' '}
            <Link to="/legal#privacy">Privacy policy</Link>.
          </span>
        </label>
        {shown('agree') && <span className="text-sm text-danger">{shown('agree')}</span>}
      </div>
      {!guest && <BotCheck ref={botCheck} onToken={setCaptcha} />}
      <SubmitButton busy={busy}>Create account</SubmitButton>
    </form>
  )
}
