import type { Session, SupabaseClient } from '@supabase/supabase-js'
import { useEffect, useMemo, useState, type ReactNode } from 'react'

import { supabase as defaultClient } from '@/lib/supabase'

import { authMessage } from './authErrors'
import { AuthContext, type Auth, type Viewer } from './context'

// Keeps the visitor's sign-in from Supabase and offers it to every page (see ./context for what pages get).

function viewerOf(session: Session | null): Viewer {
  if (!session) return 'none'
  return session.user.is_anonymous ? 'guest' : 'account'
}

export function AuthProvider({
  children,
  client = defaultClient,
}: {
  children: ReactNode
  client?: SupabaseClient | null
}) {
  const [session, setSession] = useState<Session | null>(null)
  const [ready, setReady] = useState(client === null)

  useEffect(() => {
    if (!client) return
    let active = true
    void client.auth.getSession().then(({ data }) => {
      if (!active) return
      setSession(data.session)
      setReady(true)
    })
    const { data } = client.auth.onAuthStateChange((_event, next) => setSession(next))
    return () => {
      active = false
      data.subscription.unsubscribe()
    }
  }, [client])

  const auth = useMemo<Auth>(
    () => ({
      enabled: client !== null,
      ready,
      viewer: viewerOf(session),
      client,
      getToken: async ({ becomeGuest = false, captchaToken } = {}) => {
        if (!client) return null
        const { data } = await client.auth.getSession()
        if (data.session) return data.session.access_token
        if (!becomeGuest) return null
        const { data: signedIn, error } = await client.auth.signInAnonymously(
          captchaToken ? { options: { captchaToken } } : undefined,
        )
        if (error || !signedIn.session) {
          // A failed bot check gets its own message; anything else stays general
          throw new Error(
            error?.code === 'captcha_failed'
              ? authMessage(error)
              : "We couldn't start a guest session. Please refresh the page and try again.",
          )
        }
        return signedIn.session.access_token
      },
    }),
    [client, ready, session],
  )

  return <AuthContext.Provider value={auth}>{children}</AuthContext.Provider>
}

// For tests: a fixed sign-in state, no Supabase involved
export function FixedAuthProvider({ value, children }: { value: Auth; children: ReactNode }) {
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
