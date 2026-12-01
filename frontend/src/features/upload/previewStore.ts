import { FilePreview } from '@/api/schemas'

// The checked file travels from the home page to the setup page. It's kept for this browser tab only, so a
// refresh on the setup page still works; the server keeps the file itself for an hour.
const KEY = 'strata-preview'

export function savePreview(preview: FilePreview): void {
  sessionStorage.setItem(KEY, JSON.stringify(preview))
}

export function loadPreview(): FilePreview | null {
  try {
    const parsed = FilePreview.safeParse(JSON.parse(sessionStorage.getItem(KEY) ?? 'null'))
    return parsed.success ? parsed.data : null
  } catch {
    return null
  }
}

export function clearPreview(): void {
  sessionStorage.removeItem(KEY)
}
