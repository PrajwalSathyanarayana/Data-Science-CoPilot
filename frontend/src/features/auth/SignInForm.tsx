import type { SupabaseClient } from '@supabase/supabase-js'
import { useRef, useState } from 'react'

import { emailProblem } from '@/lib/passwordRules'

import { authMessage } from './authErrors'
import { BotCheck, type BotCheckHandle } from './BotCheck'
import { FixSummary, FormError, PasswordField, SubmitButton, TextField } from './fields'

// Sign in with email and password, or have a sign-in link or a password reset link emailed. Wrong details get
// one message whichever was wrong, and asking for a link always says "sent", so nobody can test which emails
// have accounts.

export type EmailSent = { kind: 'link' | 'reset'; email: string }

interface Props {
  client: SupabaseClient
  returnTo: (path: string) => string // this site's address for a path, for links in emails
  onSignedIn: () => void
  onEmailSent: (sent: EmailSent) => void
  beforeSignIn?: () => Promise<void> // e.g. keeping a guest's ticket before the guest's sign-in is replaced
}

const BOT_CHECK_WAIT = 'The bot check is still running. Please try again in a moment.'
// The only problems said out loud when emailing a link: they don't depend on whether the account exists
const SAID_FOR_EMAILS = new Set(['over_email_send_rate_limit', 'over_request_rate_limit', 'captcha_failed'])

export function SignInForm({ client, returnTo, onSignedIn, onEmailSent, beforeSignIn }: Props) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [tried, setTried] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState('')
  const [captcha, setCaptcha] = useState<string | null>(null)
  const botCheck = useRef<BotCheckHandle>(null)
  const needsCaptcha = Boolean(import.meta.env.VITE_TURNSTILE_SITE_KEY)

  const emailError = emailProblem(email, false)
  const passwordError = password ? null : 'Enter your password.'
  const problems = [emailError, passwordError].filter(Boolean).length

  // `shown` decides which errors are said; the others count as success (see emailMe)
  async function run(action: () => Promise<{ error: unknown }>, after: () => void, shown = (_e: unknown) => true) {
    if (needsCaptcha && !captcha) {
      setFailure(BOT_CHECK_WAIT)
      return
    }
    setBusy(true)
    setFailure('')
    if (beforeSignIn) await beforeSignIn()
    const { error } = await action()
    botCheck.current?.reset()
    setBusy(false)
    if (error && shown(error)) setFailure(authMessage(error))
    else after()
  }

  function signIn(event: React.FormEvent) {
    event.preventDefault()
    setTried(true)
    if (problems) return
    void run(
      () =>
        client.auth.signInWithPassword({
          email: email.trim(),
          password,
          options: { captchaToken: captcha ?? undefined },
        }),
      onSignedIn,
    )
  }

  // A sign-in link or a reset link needs only the email
  function emailMe(kind: EmailSent['kind']) {
    setTried(true)
    if (emailError) return
    const address = email.trim()
    void run(
      () =>
        kind === 'link'
          ? client.auth.signInWithOtp({
              email: address,
              options: {
                shouldCreateUser: false,
                emailRedirectTo: returnTo('/signin'),
                captchaToken: captcha ?? undefined,
              },
            })
          : client.auth.resetPasswordForEmail(address, {
              redirectTo: returnTo('/signin?reset=1'),
              captchaToken: captcha ?? undefined,
            }),
      () => onEmailSent({ kind, email: address }),
      // An email without an account is answered with an error; saying so would show who has an account
      (error) => SAID_FOR_EMAILS.has(String((error as { code?: unknown }).code)),
    )
  }

  return (
    <form noValidate onSubmit={signIn} className="flex flex-col gap-4">
      {tried && <FixSummary count={problems} />}
      <FormError message={failure} />
      <TextField
        label="Email"
        type="email"
        autoComplete="email"
        value={email}
        onChange={setEmail}
        error={tried ? (emailError ?? undefined) : undefined}
      />
      <PasswordField
        label="Password"
        autoComplete="current-password"
        value={password}
        onChange={setPassword}
        error={tried ? (passwordError ?? undefined) : undefined}
      />
      <BotCheck ref={botCheck} onToken={setCaptcha} />
      <SubmitButton busy={busy}>Sign in</SubmitButton>
      <div className="flex flex-wrap justify-between gap-3 text-sm">
        <button type="button" onClick={() => emailMe('link')} className="min-h-10 text-link">
          Email me a sign-in link
        </button>
        <button type="button" onClick={() => emailMe('reset')} className="min-h-10 text-link">
          Forgot password?
        </button>
      </div>
    </form>
  )
}
