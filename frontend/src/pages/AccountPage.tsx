import type { User } from '@supabase/supabase-js'
import { useEffect, useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router'

import { useUsage } from '@/api/analyze'
import { useToast } from '@/components/Toast'
import { DeleteCard, DownloadCard } from '@/features/account/DataCards'
import { ProfileCard } from '@/features/account/ProfileCard'
import { SecurityCard } from '@/features/account/SecurityCard'
import { TwoStepCard } from '@/features/account/TwoStepCard'
import { UsageCard } from '@/features/account/UsageCard'
import { useAuth } from '@/features/auth/context'
import { fetchProfile, type Profile } from '@/features/auth/profiles'
import { usePageTitle } from '@/lib/pageTitle'

// /account: reports left, profile, sign-in and security, two-step sign-in, download your data, delete the account.
// Only for people with an account: a visitor is sent to sign in first, a guest is asked to create an account.

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="mx-auto flex w-full max-w-[820px] flex-col gap-7 px-6 pt-12 pb-24">
      <h1 className="m-0 text-[30px] font-bold">Account</h1>
      {children}
    </div>
  )
}

function Message({ children }: { children: React.ReactNode }) {
  return <p className="m-0 text-base leading-relaxed text-text-2">{children}</p>
}

type Loaded = { kind: 'loading' } | { kind: 'failed' } | { kind: 'ready'; user: User; profile: Profile | null }

export function AccountPage() {
  const auth = useAuth()
  const client = auth.client ?? null
  const navigate = useNavigate()
  const usage = useUsage()
  const [toast, say] = useToast()
  const [loaded, setLoaded] = useState<Loaded>({ kind: 'loading' })
  const signedIn = auth.ready && auth.viewer === 'account'
  usePageTitle('Account - Strata')

  useEffect(() => {
    if (!client || !signedIn) return
    let active = true
    void (async () => {
      const { data, error } = await client.auth.getUser()
      if (error || !data.user) {
        if (active) setLoaded({ kind: 'failed' })
        return
      }
      const profile = await fetchProfile(client, data.user.id).catch(() => undefined)
      if (!active) return
      setLoaded(profile === undefined ? { kind: 'failed' } : { kind: 'ready', user: data.user, profile })
    })()
    return () => {
      active = false
    }
  }, [client, signedIn])

  if (!auth.enabled || !client) {
    return (
      <Shell>
        <Message>Accounts aren't turned on for this copy of Strata.</Message>
      </Shell>
    )
  }
  if (!auth.ready) return <Shell>{null}</Shell>
  if (auth.viewer === 'none') return <Navigate to="/signin?next=%2Faccount" replace />
  if (auth.viewer === 'guest') {
    return (
      <Shell>
        <Message>
          You're using Strata as a guest, so there's no account to manage yet.{' '}
          <Link to="/signin?mode=signup">Create an account</Link> to keep your report and get 2 reports a day.
        </Message>
      </Shell>
    )
  }
  if (loaded.kind === 'loading') {
    return (
      <Shell>
        <Message>Loading your account...</Message>
      </Shell>
    )
  }
  if (loaded.kind === 'failed') {
    return (
      <Shell>
        <Message>We couldn't load your account. Please refresh the page.</Message>
      </Shell>
    )
  }
  // Signed in with Google or GitHub but never finished: the Sign in page asks for the names and username
  if (!loaded.profile) return <Navigate to="/signin?next=%2Faccount" replace />

  const { user, profile } = loaded
  const email = user.email ?? ''
  const personal = [profile.first_name, profile.last_name, profile.username, email.split('@')[0] ?? '']
  const getToken = () => auth.getToken()
  const goHome = () => navigate('/', { replace: true })

  return (
    <Shell>
      <UsageCard usage={usage.data} />
      <ProfileCard
        client={client}
        profile={profile}
        email={email}
        onSaved={(next, message) => {
          setLoaded({ kind: 'ready', user, profile: next })
          say(message)
        }}
      />
      <SecurityCard client={client} email={email} personal={personal} onDone={say} onSignedOut={goHome} />
      <TwoStepCard client={client} onDone={say} />
      <DownloadCard getToken={getToken} />
      <DeleteCard
        username={profile.username}
        getToken={getToken}
        onDeleted={() => {
          // The account is gone on the server; forget the sign-in kept in this browser too
          void client.auth.signOut({ scope: 'local' }).finally(goHome)
        }}
      />
      {toast}
    </Shell>
  )
}
