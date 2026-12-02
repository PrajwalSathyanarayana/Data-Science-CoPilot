import type { SupabaseClient } from '@supabase/supabase-js'
import { vi } from 'vitest'

import type { Auth } from '@/features/auth/context'

// A stand-in for Supabase's client in sign-in tests: it remembers the session, answers each call the way a test
// sets up, and records every call, so tests can check exactly what the page asked for.

export interface FakeUser {
  id: string
  email?: string
  is_anonymous?: boolean
  user_metadata?: Record<string, unknown>
}

export interface FakeSetup {
  user?: FakeUser | null // signed in already
  twoStep?: boolean // the account has a confirmed authenticator app
  profile?: Record<string, unknown> | null
  signInError?: { code: string; status: number } | null
  otpError?: { code: string; status: number } | null
  signUpSession?: boolean // Supabase signs the person straight in (email confirmation off)
  insertError?: { code: string } | null
  verifyError?: { code: string; status: number } | null
  identities?: { provider: string; identity_data?: Record<string, unknown> }[] // linked sign-ins
  updateError?: { code: string } | null // saving the profile row
  updateUserError?: { code: string; status: number } | null
}

export function fakeSupabase(setup: FakeSetup = {}) {
  let user: FakeUser | null = setup.user ?? null
  let passedTwoStep = false
  let profile = setup.profile ?? null
  let twoStep = setup.twoStep ?? false
  let pending: string | null = null // an authenticator app being set up
  let identities = (setup.identities ?? [{ provider: 'email' }]).map((i, n) => ({ id: `identity-${n}`, ...i }))
  // Each sign-in has its own token, so tests can tell which one a request was sent with
  const session = () => (user ? { user, access_token: `token-${user.id}` } : null)

  const auth = {
    getSession: vi.fn(async () => ({ data: { session: session() }, error: null })),
    onAuthStateChange: vi.fn(() => ({ data: { subscription: { unsubscribe: () => undefined } } })),
    signInWithPassword: vi.fn(async () => {
      if (setup.signInError) return { data: { session: null }, error: setup.signInError }
      user = { id: 'user-1', email: 'priya@example.com', user_metadata: {} }
      return { data: { session: session() }, error: null }
    }),
    signInWithOtp: vi.fn(async () => ({ data: {}, error: setup.otpError ?? null })),
    resetPasswordForEmail: vi.fn(async () => ({ data: {}, error: null })),
    signUp: vi.fn(async (args: { email: string; options: { data: Record<string, unknown> } }) => {
      if (!setup.signUpSession) return { data: { session: null, user: null }, error: null }
      user = { id: 'user-2', email: args.email, user_metadata: args.options.data }
      return { data: { session: session() }, error: null }
    }),
    getUser: vi.fn(async () => ({ data: { user }, error: user ? null : { code: 'no_user' } })),
    updateUser: vi.fn(async () => ({ data: { user }, error: setup.updateUserError ?? null })),
    getUserIdentities: vi.fn(async () => ({ data: { identities }, error: null })),
    unlinkIdentity: vi.fn(async (identity: { id: string }) => {
      if (identities.length <= 1) return { data: null, error: { code: 'single_identity_not_deletable', status: 422 } }
      identities = identities.filter((i) => i.id !== identity.id)
      return { data: {}, error: null }
    }),
    signInWithOAuth: vi.fn(async () => ({ data: {}, error: null })),
    linkIdentity: vi.fn(async () => ({ data: {}, error: null })),
    signOut: vi.fn(async () => {
      user = null
      return { error: null }
    }),
    mfa: {
      getAuthenticatorAssuranceLevel: vi.fn(async () => ({
        data: {
          currentLevel: passedTwoStep ? 'aal2' : 'aal1',
          nextLevel: twoStep ? 'aal2' : 'aal1',
        },
        error: null,
      })),
      listFactors: vi.fn(async () => {
        const verified = twoStep ? [{ id: 'factor-1', status: 'verified', factor_type: 'totp' }] : []
        const all = pending ? [...verified, { id: pending, status: 'unverified', factor_type: 'totp' }] : verified
        return { data: { totp: verified, all }, error: null }
      }),
      enroll: vi.fn(async () => {
        pending = 'factor-new'
        const qr = 'data:image/svg+xml;utf-8,<svg/>'
        return { data: { id: pending, totp: { qr_code: qr, secret: 'JBSWY3DPEHPK3PXP' } }, error: null }
      }),
      unenroll: vi.fn(async ({ factorId }: { factorId: string }) => {
        if (factorId === pending) pending = null
        else twoStep = false
        return { data: {}, error: null }
      }),
      challengeAndVerify: vi.fn(async ({ factorId }: { factorId: string; code: string }) => {
        if (setup.verifyError) return { data: null, error: setup.verifyError }
        passedTwoStep = true
        if (factorId === pending) {
          pending = null
          twoStep = true
        }
        return { data: {}, error: null }
      }),
    },
  }

  const inserted: Record<string, unknown>[] = []
  const updated: Record<string, unknown>[] = []
  const from = vi.fn(() => ({
    update: (row: Record<string, unknown>) => ({
      eq: async () => {
        if (setup.updateError) return { error: setup.updateError }
        updated.push(row)
        profile = { ...profile, ...row }
        return { error: null }
      },
    }),
    select: () => ({ eq: () => ({ maybeSingle: async () => ({ data: profile, error: null }) }) }),
    insert: async (row: Record<string, unknown>) => {
      if (setup.insertError) return { error: setup.insertError }
      inserted.push(row)
      profile = { ...row, created_at: '2026-12-01T00:00:00Z' }
      return { error: null }
    },
  }))

  const client = { auth, from } as unknown as SupabaseClient
  return { client, auth, from, inserted, updated }
}

// Sign-in state for a page test, with the fake client
export function authWith(client: SupabaseClient, viewer: Auth['viewer'] = 'none'): Auth {
  return { enabled: true, ready: true, viewer, client, getToken: async () => null }
}
