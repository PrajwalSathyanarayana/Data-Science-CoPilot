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
}

export function fakeSupabase(setup: FakeSetup = {}) {
  let user: FakeUser | null = setup.user ?? null
  let passedTwoStep = false
  let profile = setup.profile ?? null
  const session = () => (user ? { user, access_token: 'token' } : null)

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
    updateUser: vi.fn(async () => ({ data: { user }, error: null })),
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
          nextLevel: setup.twoStep ? 'aal2' : 'aal1',
        },
        error: null,
      })),
      listFactors: vi.fn(async () => ({
        data: { totp: setup.twoStep ? [{ id: 'factor-1', status: 'verified' }] : [] },
        error: null,
      })),
      challengeAndVerify: vi.fn(async () => {
        if (setup.verifyError) return { data: null, error: setup.verifyError }
        passedTwoStep = true
        return { data: {}, error: null }
      }),
    },
  }

  const inserted: Record<string, unknown>[] = []
  const from = vi.fn(() => ({
    select: () => ({ eq: () => ({ maybeSingle: async () => ({ data: profile, error: null }) }) }),
    insert: async (row: Record<string, unknown>) => {
      if (setup.insertError) return { error: setup.insertError }
      inserted.push(row)
      profile = { ...row, created_at: '2026-12-01T00:00:00Z' }
      return { error: null }
    },
  }))

  const client = { auth, from } as unknown as SupabaseClient
  return { client, auth, from, inserted }
}

// Sign-in state for a page test, with the fake client
export function authWith(client: SupabaseClient, viewer: Auth['viewer'] = 'none'): Auth {
  return { enabled: true, ready: true, viewer, client, getToken: async () => null }
}
