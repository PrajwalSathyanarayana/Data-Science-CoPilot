import { useSiteStatus } from '@/api/site'

// The notice everyone sees when the month's budget is nearly used or used up. Nothing shows while it loads, or
// if the API can't be reached.
export function SiteBanner() {
  const { data } = useSiteStatus()
  if (!data?.banner) return null
  return (
    <div role="status" className="border-b border-warn-line bg-warn-bg px-6 py-2.5 text-center text-sm text-warn">
      {data.banner}
    </div>
  )
}
