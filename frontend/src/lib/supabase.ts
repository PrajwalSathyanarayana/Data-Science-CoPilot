import { createClient, type SupabaseClient } from '@supabase/supabase-js'

// The Supabase client for sign-in. It uses only the project's address and its publishable key, which is meant to
// be public (the browser sends it with every sign-in); the secret key never comes near the website.
// Without the two settings the site runs in open mode, like the API in development: no sign-in at all.

const url = import.meta.env.VITE_SUPABASE_URL as string | undefined
const publishableKey = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY as string | undefined

export const supabase: SupabaseClient | null =
  url && publishableKey
    ? createClient(url, publishableKey, { auth: { persistSession: true, autoRefreshToken: true } })
    : null
