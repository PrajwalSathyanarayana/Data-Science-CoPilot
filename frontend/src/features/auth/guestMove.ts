import type { SupabaseClient } from '@supabase/supabase-js'
import { z } from 'zod'

import { claimGuestReport, requestGuestTicket } from '@/api/account'
import { ApiError } from '@/api/client'

// A guest who signs in to an account they already have brings their guest report with them. Signing in replaces
// the guest's sign-in in this browser, so first, while still the guest, the page asks the server for a ticket and
// keeps it here (it lasts a day: enough for an email link or a trip to Google or GitHub). Once the account is
// signed in, the ticket moves the report. A guest who creates an account instead keeps the same sign-in, and the
// ticket then moves nothing.

const KEY = 'strata.guest-report-ticket'
const Stored = z.object({ ticket: z.string(), expires_at: z.string() })
const FRESH_ENOUGH_MS = 60 * 60 * 1000 // a kept ticket with less than an hour left is replaced

function read(): z.infer<typeof Stored> | null {
  try {
    const parsed = Stored.safeParse(JSON.parse(localStorage.getItem(KEY) ?? 'null'))
    if (parsed.success && Date.parse(parsed.data.expires_at) > Date.now()) return parsed.data
  } catch {
    // Unreadable: treated as no ticket
  }
  localStorage.removeItem(KEY)
  return null
}

// Called while the visitor is a guest. Never stops a sign-in: without a ticket the report just stays with the guest
export async function keepGuestTicket(client: SupabaseClient): Promise<void> {
  const { data } = await client.auth.getSession()
  const session = data.session
  if (!session?.user.is_anonymous) return
  const kept = read()
  if (kept && Date.parse(kept.expires_at) - Date.now() > FRESH_ENOUGH_MS) return
  try {
    localStorage.setItem(KEY, JSON.stringify(await requestGuestTicket(session.access_token)))
  } catch {
    // The server couldn't be reached: the sign-in goes ahead anyway
  }
}

// Called once an account is fully signed in (after the two-step code, if it has one). Returns how many moved
export async function moveGuestReport(client: SupabaseClient): Promise<number> {
  const kept = read()
  if (!kept) return 0
  const { data } = await client.auth.getSession()
  const session = data.session
  if (!session || session.user.is_anonymous) return 0
  try {
    const moved = await claimGuestReport(kept.ticket, session.access_token)
    localStorage.removeItem(KEY)
    return moved
  } catch (error) {
    // A ticket the server refused can never work; anything else is tried again on the next sign-in check
    if (error instanceof ApiError && error.status === 400) localStorage.removeItem(KEY)
    return 0
  }
}
