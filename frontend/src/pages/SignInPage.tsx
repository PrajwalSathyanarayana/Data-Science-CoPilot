import type { User } from '@supabase/supabase-js'
import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'

import { useAuth } from '@/features/auth/context'
import { keepGuestTicket, moveGuestReport } from '@/features/auth/guestMove'
import { OAuthButtons } from '@/features/auth/OAuthButtons'
import { createProfile, fetchProfile, profileHints, signUpNotes } from '@/features/auth/profiles'
import { SignInForm } from '@/features/auth/SignInForm'
import { SignUpForm } from '@/features/auth/SignUpForm'
import { CodeStep, EmailSentStep, FinishSetup, NewPassword } from '@/features/auth/steps'
import { usePageTitle } from '@/lib/pageTitle'
import { USERNAME_RULE } from '@/lib/passwordRules'

// /signin: sign in or create an account (?mode=signup opens that tab). People come back here from email links
// and from Google or GitHub, already signed in; the page then works out what is still needed (the
// two-step code, their details, a new password) before sending them on to ?next= or My reports.

type Step =
  | { kind: 'checking' }
  | { kind: 'form' }
  | { kind: 'code' }
  | { kind: 'finish'; user: User; needsProfile: boolean; needsPassword: boolean; needsTerms: boolean }
  | { kind: 'reset' }
  | { kind: 'sent'; sent: 'signup' | 'link' | 'reset'; email: string }

// Only this site's own pages: never an outside address from the link
function safeNext(value: string | null): string {
  return value && value.startsWith('/') && !value.startsWith('//') ? value : '/reports'
}

export function SignInPage() {
  const auth = useAuth()
  const client = auth.client ?? null
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<'signin' | 'signup'>(params.get('mode') === 'signup' ? 'signup' : 'signin')
  const [step, setStep] = useState<Step>({ kind: 'checking' })
  const next = safeNext(params.get('next'))
  const resetting = params.has('reset')
  usePageTitle(tab === 'signup' ? 'Create account - Strata' : 'Sign in - Strata')
  const returnTo = useCallback((path: string) => new URL(path, window.location.origin).toString(), [])

  // What someone already signed in still needs, or on to where they were going
  const resolve = useCallback(async () => {
    if (!client) return
    const { data } = await client.auth.getSession()
    const user = data.session?.user
    if (!user || user.is_anonymous) {
      setStep((s) => (s.kind === 'checking' ? { kind: 'form' } : s))
      // A guest's ticket is ready before they press anything (each sign-in also makes sure of it)
      if (user) void keepGuestTicket(client)
      return
    }
    const level = await client.auth.mfa.getAuthenticatorAssuranceLevel()
    if (level.data?.nextLevel === 'aal2' && level.data.currentLevel !== 'aal2') {
      setStep({ kind: 'code' })
      return
    }
    // Signed in for good: a report made as a guest in this browser moves to this account
    if ((await moveGuestReport(client)) > 0) void queryClient.invalidateQueries({ queryKey: ['my-reports'] })
    if (resetting) {
      setStep({ kind: 'reset' })
      return
    }
    let profile = await fetchProfile(client, user.id).catch(() => null)
    const notes = signUpNotes(user)
    // Details given on the sign-up form are saved as soon as the email is confirmed
    const hints = profileHints(user)
    if (
      !profile &&
      !notes.needsPassword &&
      notes.acceptedTerms &&
      hints.first_name &&
      hints.last_name &&
      USERNAME_RULE.test(hints.username)
    ) {
      const saved = await createProfile(client, user.id, hints)
      if (saved.ok) profile = await fetchProfile(client, user.id).catch(() => null)
    }
    const needs = {
      needsProfile: !profile,
      needsPassword: notes.needsPassword,
      needsTerms: !profile && !notes.acceptedTerms,
    }
    if (needs.needsProfile || needs.needsPassword || needs.needsTerms) setStep({ kind: 'finish', user, ...needs })
    else navigate(next, { replace: true })
  }, [client, navigate, next, queryClient, resetting])

  useEffect(() => {
    if (!auth.ready) return
    // Reads the sign-in from Supabase, an outside system, whenever it changes
    // oxlint-disable-next-line react/set-state-in-effect
    void resolve()
  }, [auth.ready, auth.viewer, resolve])

  // A reset link signs the person in for one purpose: choosing a new password
  useEffect(() => {
    if (!client) return
    const { data } = client.auth.onAuthStateChange((event) => {
      if (event === 'PASSWORD_RECOVERY') setStep({ kind: 'reset' })
    })
    return () => data.subscription.unsubscribe()
  }, [client])

  let body: React.ReactNode
  if (!auth.enabled || !client) {
    body = (
      <section className="flex flex-col gap-3">
        <h1 className="m-0 text-[28px] font-bold">Sign-in isn't set up here</h1>
        <p className="m-0 text-muted">
          This copy of Strata runs without accounts. You can analyse a file straight away.
        </p>
        <Link to="/" className="w-fit">
          Analyse a file
        </Link>
      </section>
    )
  } else if (!auth.ready || step.kind === 'checking') {
    body = (
      <p role="status" className="m-0 text-muted">
        Checking your sign-in...
      </p>
    )
  } else if (step.kind === 'code') {
    body = (
      <CodeStep
        client={client}
        onDone={() => void resolve()}
        onBack={() => void client.auth.signOut().then(() => setStep({ kind: 'form' }))}
      />
    )
  } else if (step.kind === 'finish') {
    body = <FinishSetup client={client} {...step} onDone={() => navigate(next, { replace: true })} />
  } else if (step.kind === 'reset') {
    body = <NewPassword client={client} onDone={() => navigate(next, { replace: true })} />
  } else if (step.kind === 'sent') {
    body = <EmailSentStep kind={step.sent} email={step.email} onBack={() => setStep({ kind: 'form' })} />
  } else {
    const guest = auth.viewer === 'guest'
    const signingUp = tab === 'signup'
    const keepTicket = guest && !signingUp ? () => keepGuestTicket(client) : undefined
    body = (
      <div className="flex flex-col gap-6">
        <div
          role="tablist"
          aria-label="Sign in or create an account"
          className="grid grid-cols-2 gap-1 rounded-xl border border-line bg-surface p-1"
        >
          {(['signin', 'signup'] as const).map((key) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={tab === key}
              onClick={() => setTab(key)}
              className={`min-h-11 rounded-[9px] text-[15px] font-medium ${tab === key ? 'bg-good-bg text-text' : 'text-muted'}`}
            >
              {key === 'signin' ? 'Sign in' : 'Create account'}
            </button>
          ))}
        </div>
        <h1 className="m-0 text-[28px] font-bold">{signingUp ? 'Create your Strata account' : 'Welcome back'}</h1>
        {guest && !signingUp && (
          <p className="m-0 rounded-xl border border-good-line bg-good-bg px-4 py-3 text-sm text-text">
            You're using Strata as a guest. Your guest report moves to your account when you sign in.
          </p>
        )}
        <OAuthButtons
          client={client}
          link={guest && signingUp}
          returnTo={returnTo(`/signin?next=${encodeURIComponent(next)}`)}
          beforeSignIn={keepTicket}
        />
        <div className="flex items-center gap-3 text-sm text-faint">
          <span className="h-px flex-1 bg-line" />
          or with email
          <span className="h-px flex-1 bg-line" />
        </div>
        {signingUp ? (
          <SignUpForm
            client={client}
            guest={guest}
            returnTo={returnTo}
            onSignedUp={() => void resolve()}
            onEmailSent={(email) => setStep({ kind: 'sent', sent: 'signup', email })}
          />
        ) : (
          <SignInForm
            client={client}
            beforeSignIn={keepTicket}
            returnTo={returnTo}
            onSignedIn={() => void resolve()}
            onEmailSent={({ kind, email }) => setStep({ kind: 'sent', sent: kind, email })}
          />
        )}
        {auth.viewer === 'none' && (
          <div className="flex flex-col gap-1 border-t border-line pt-5 text-center">
            <Link to="/" className="font-medium">
              Continue as a guest
            </Link>
            <p className="m-0 text-[13px] text-faint">1 free report, kept for 7 days. Signing up later keeps it.</p>
          </div>
        )}
      </div>
    )
  }

  return <div className="mx-auto w-full max-w-[460px] px-6 pt-12 pb-24">{body}</div>
}
