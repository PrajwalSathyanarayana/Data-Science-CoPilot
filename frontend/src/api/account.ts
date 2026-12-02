import { z } from 'zod'

import { authHeader } from './analyze'
import { apiFetch, apiUrl, ApiError, errorFrom, NETWORK_PROBLEM } from './client'

// The account's own server calls: downloading your data (GET /api/me/export), deleting the account
// (DELETE /api/me), and moving a guest's report to the account they sign in to. Everything else on the account
// page talks to Supabase directly with the person's own sign-in.

// Saves the export as a file on the person's computer, with the name the server chose
export async function downloadMyData(token: string | null): Promise<void> {
  let response: Response
  try {
    response = await fetch(apiUrl('/api/me/export'), { headers: { Accept: 'application/json', ...authHeader(token) } })
  } catch {
    throw new ApiError(0, NETWORK_PROBLEM)
  }
  if (!response.ok) {
    throw errorFrom(response.status, await response.json().catch(() => null))
  }
  const name = response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1] ?? 'strata-data.json'
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = name
  document.body.append(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

// Deletes the profile, every report and file, and the sign-in. `confirm` is the username, typed by the person.
export async function deleteAccount(confirm: string, token: string | null): Promise<void> {
  await apiFetch('/api/me', z.unknown(), {
    method: 'DELETE',
    headers: { 'Content-Type': 'application/json', ...authHeader(token) },
    body: JSON.stringify({ confirm }),
  })
}

const GuestTicket = z.object({ ticket: z.string(), expires_at: z.string() })
export type GuestTicket = z.infer<typeof GuestTicket>

// Asked for with the guest's own sign-in, just before they sign in to an account they already have
export function requestGuestTicket(token: string): Promise<GuestTicket> {
  return apiFetch('/api/me/guest-ticket', GuestTicket, { method: 'POST', headers: authHeader(token) })
}

// With the account's sign-in: moves that guest's report to the account. Returns how many moved
export async function claimGuestReport(ticket: string, token: string): Promise<number> {
  const answer = await apiFetch('/api/me/claim-guest-report', z.object({ moved: z.number() }), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeader(token) },
    body: JSON.stringify({ ticket }),
  })
  return answer.moved
}
