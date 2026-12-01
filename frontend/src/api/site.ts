import { useQuery } from '@tanstack/react-query'

import { apiFetch } from './client'
import { SiteStatus } from './schemas'

// The site-wide banner ("only a few reports left", "paused until the 1st"). Checked every few minutes; if the
// API can't be reached the page simply shows no banner.
export function useSiteStatus() {
  return useQuery({
    queryKey: ['site'],
    queryFn: () => apiFetch('/api/site', SiteStatus),
    staleTime: 5 * 60_000,
    refetchInterval: 5 * 60_000,
  })
}
