import type { SupabaseClient, User } from '@supabase/supabase-js'

// The signed-in person's profile row (names and username). Row security lets each person read and create only
// their own, so these calls go straight to Supabase with the person's own sign-in.

export interface Profile {
  id: string
  first_name: string
  last_name: string
  username: string
  created_at: string
}

export interface NewProfile {
  first_name: string
  last_name: string
  username: string
}

export async function fetchProfile(client: SupabaseClient, userId: string): Promise<Profile | null> {
  const { data, error } = await client.from('profiles').select('*').eq('id', userId).maybeSingle()
  if (error) throw error
  return (data as Profile | null) ?? null
}

export type SaveResult = { ok: true } | { ok: false; usernameTaken: boolean }

export async function createProfile(client: SupabaseClient, userId: string, profile: NewProfile): Promise<SaveResult> {
  const { error } = await client.from('profiles').insert({ id: userId, ...profile })
  if (!error) return { ok: true }
  // 23505: the username is already someone's (the unique rule ignores capitals)
  return { ok: false, usernameTaken: error.code === '23505' }
}

// Changing names or username from the account page. Row security lets people change only these three columns of
// their own row; the unique rule on usernames still decides when two people want the same one.
export async function updateProfile(client: SupabaseClient, userId: string, profile: NewProfile): Promise<SaveResult> {
  const { error } = await client.from('profiles').update(profile).eq('id', userId)
  if (!error) return { ok: true }
  return { ok: false, usernameTaken: error.code === '23505' }
}

// What a sign-up or a Google/GitHub sign-in already told us, to fill the "finish setting up" form
export function profileHints(user: User): NewProfile {
  const meta = (user.user_metadata ?? {}) as Record<string, unknown>
  const text = (key: string) => (typeof meta[key] === 'string' ? (meta[key] as string).trim() : '')
  let first = text('first_name') || text('given_name')
  let last = text('last_name') || text('family_name')
  const full = text('full_name') || text('name')
  if (!first && full) {
    const parts = full.split(/\s+/)
    first = parts[0] ?? ''
    last = last || parts.slice(1).join(' ')
  }
  return { first_name: first, last_name: last, username: text('username') }
}

// What the sign-up form recorded in the account (Supabase keeps it until the email is confirmed)
export interface SignUpNotes {
  acceptedTerms: boolean
  needsPassword: boolean // a guest who signed up chooses a password after confirming their email
}

export function signUpNotes(user: User): SignUpNotes {
  const meta = (user.user_metadata ?? {}) as Record<string, unknown>
  return { acceptedTerms: typeof meta.accepted_terms_at === 'string', needsPassword: meta.needs_password === true }
}
