import { z } from 'zod'

import { authHeader } from './analyze'
import { apiFetch, apiUrl, ApiError, errorFrom, NETWORK_PROBLEM } from './client'

// The account page's two server calls: downloading your data (GET /api/me/export) and deleting the account
// (DELETE /api/me). Everything else on the page talks to Supabase directly with the person's own sign-in.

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
