// Leaves the page for a link (a download). Kept in one place so tests can watch it instead of navigating.
export function openLink(url: string): void {
  window.location.assign(url)
}
