import { useQuery } from '@tanstack/react-query'

import { apiFetch } from './client'
import { ReportStatus } from './report'

// A sample report on made-up data (GET /api/examples/<slug>): open to everyone, no sign-in. It comes in the same
// shape as a finished report, with download links that don't expire. Samples never change, so it is asked once.

export function useSampleReport(slug: string) {
  return useQuery({
    queryKey: ['sample', slug],
    queryFn: () => apiFetch(`/api/examples/${encodeURIComponent(slug)}`, ReportStatus),
    staleTime: Infinity,
  })
}
