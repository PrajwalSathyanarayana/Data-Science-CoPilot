import { z } from 'zod'

import { apiFetch } from './client'

// Whether a username can be chosen (GET /api/usernames/<name>), asked while someone types it. The answer never
// says who has a name; saving the profile is what finally decides.

const Availability = z.object({ username: z.string(), available: z.boolean(), reason: z.string().nullable() })
export type Availability = z.infer<typeof Availability>

export function checkUsername(username: string, signal?: AbortSignal): Promise<Availability> {
  return apiFetch(`/api/usernames/${encodeURIComponent(username)}`, Availability, { signal })
}
