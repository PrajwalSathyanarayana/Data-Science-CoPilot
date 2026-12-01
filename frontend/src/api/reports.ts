import { useQuery } from '@tanstack/react-query'
import { z } from 'zod'

import { useAuth } from '@/features/auth/context'

import { authHeader } from './analyze'
import { apiFetch } from './client'

// The signed-in person's (or guest's) reports, newest first (GET /api/me/reports), and deleting one
// (DELETE /api/me/reports/<id>). Deleted reports are never listed.

export const ReportSummary = z.object({
  report_id: z.string(),
  dataset_name: z.string().nullable(),
  status: z.enum(['queued', 'running', 'done', 'failed']),
  step: z.string().nullable().optional(),
  created_at: z.string(),
  finished_at: z.string().nullable(),
  expires_at: z.string().nullable(), // guests' reports only
})
export type ReportSummary = z.infer<typeof ReportSummary>

const MyReports = z.object({ reports: z.array(ReportSummary), as_of: z.string() })

const RUNNING_POLL_MS = 5000

export function useMyReports() {
  const auth = useAuth()
  return useQuery({
    queryKey: ['my-reports', auth.viewer],
    enabled: auth.enabled && auth.ready && auth.viewer !== 'none',
    queryFn: async () => apiFetch('/api/me/reports', MyReports, { headers: authHeader(await auth.getToken()) }),
    // While one is running, the list is asked for again, so it turns to Done by itself
    refetchInterval: (query) =>
      query.state.data?.reports.some((r) => r.status === 'queued' || r.status === 'running') ? RUNNING_POLL_MS : false,
  })
}

export async function deleteReport(reportId: string, token: string | null): Promise<void> {
  await apiFetch(`/api/me/reports/${encodeURIComponent(reportId)}`, z.unknown(), {
    method: 'DELETE',
    headers: authHeader(token),
  })
}
