import type { SupabaseClient } from '@supabase/supabase-js'
import { createContext, useContext } from 'react'

// Who is using the site: nobody yet, a guest (Supabase's anonymous sign-in) or an account. Pages ask for a
// token when they call the API; starting an analysis may first make the visitor a guest.

export type Viewer = 'none' | 'guest' | 'account'

export interface Auth {
  enabled: boolean // false in open mode (no accounts on this server)
  ready: boolean // the saved sign-in, if any, has been read
  viewer: Viewer
  // The token for the API. With becomeGuest, someone not signed in is signed in as a guest first (with the bot
  // check's token when Supabase's CAPTCHA is on).
  getToken: (options?: { becomeGuest?: boolean; captchaToken?: string }) => Promise<string | null>
  // Supabase's client, for the sign-in and account pages; absent in open mode
  client?: SupabaseClient | null
}

export const AuthContext = createContext<Auth | null>(null)

export function useAuth(): Auth {
  const auth = useContext(AuthContext)
  if (!auth) throw new Error('useAuth must be used inside AuthProvider')
  return auth
}
