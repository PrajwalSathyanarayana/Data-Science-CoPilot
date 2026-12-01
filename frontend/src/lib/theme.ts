// Light or dark. The page starts with the choice already applied (a small script in index.html runs before the
// first paint); this module reads and changes it afterwards. A saved choice wins over the device's setting.

export type Theme = 'light' | 'dark'

export const THEME_KEY = 'strata-theme'

export function currentTheme(): Theme {
  return document.documentElement.getAttribute('data-theme') === 'light' ? 'light' : 'dark'
}

export function applyTheme(theme: Theme, remember = true): void {
  document.documentElement.setAttribute('data-theme', theme)
  if (remember) {
    try {
      localStorage.setItem(THEME_KEY, theme)
    } catch {
      // Private browsing can refuse storage; the choice then lasts only for this page
    }
  }
}
