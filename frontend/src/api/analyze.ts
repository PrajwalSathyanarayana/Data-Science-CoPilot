import { useQuery } from '@tanstack/react-query'
import { z } from 'zod'

import { useAuth } from '@/features/auth/context'

import { apiFetch } from './client'

// Starting an analysis (POST /api/analyze) and what the caller has left (GET /api/me/usage).

export const AnalyzeAccepted = z.object({
  report_id: z.string().regex(/^[0-9a-f]{32}$/),
  status: z.enum(['queued', 'running', 'done', 'failed']),
  status_url: z.string(),
})
export type AnalyzeAccepted = z.infer<typeof AnalyzeAccepted>

export const Usage = z.object({
  can_start: z.boolean(),
  message: z.string().nullable(),
  reason: z.string().nullable(), // why a new report can't start, e.g. "daily"
  reports_left_today: z.number().int().nullable(),
  reports_left_this_month: z.number().int().nullable(),
  // The limits themselves (signed-in people only), for "1 of 2" on the account page
  reports_per_day: z.number().int().nullable().optional(),
  reports_per_month: z.number().int().nullable().optional(),
  is_guest: z.boolean(),
})
export type Usage = z.infer<typeof Usage>

// The settings sent with the analysis; the server refuses unknown keys, so only these are ever sent
export interface AnalysisSettings {
  target_column?: string
  hypothesis_count: number
  model_rec_count: number
  date_dayfirst?: boolean
  units?: Record<string, string>
}

export function authHeader(token: string | null): Record<string, string> {
  return token ? { Authorization: `Bearer ${token}` } : {}
}

export function startAnalysis(previewId: string, settings: AnalysisSettings, token: string | null) {
  const form = new FormData()
  form.append('preview_id', previewId)
  form.append('config', JSON.stringify(settings))
  return apiFetch('/api/analyze', AnalyzeAccepted, { method: 'POST', body: form, headers: authHeader(token) })
}

// What the signed-in person or guest can still run. Only asked once someone is signed in: a visitor who isn't
// yet a guest always has their free report (the site-wide pause shows in the banner).
export function useUsage() {
  const auth = useAuth()
  return useQuery({
    queryKey: ['usage', auth.viewer],
    enabled: auth.enabled && auth.ready && auth.viewer !== 'none',
    queryFn: async () => apiFetch('/api/me/usage', Usage, { headers: authHeader(await auth.getToken()) }),
  })
}
