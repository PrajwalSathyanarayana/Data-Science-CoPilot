import { useEffect } from 'react'

// Sets the browser tab's title while a page is open, and puts the previous one back when it closes. Nothing
// happens while the title isn't known yet (null), so a loading page keeps the site's own title.
export function usePageTitle(title: string | null) {
  useEffect(() => {
    if (!title) return
    const before = document.title
    document.title = title
    return () => {
      document.title = before
    }
  }, [title])
}
