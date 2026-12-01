import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterAll, afterEach, beforeAll } from 'vitest'

import { server } from './server'

// Requests the tests didn't plan for fail loudly instead of reaching anything real
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
afterAll(() => server.close())

// Each test starts from a clean page: dark theme, nothing saved, the opening animation already seen, default API
afterEach(() => {
  cleanup()
  server.resetHandlers()
  localStorage.clear()
  sessionStorage.clear()
  sessionStorage.setItem('strata-intro-seen', '1')
  document.documentElement.setAttribute('data-theme', 'dark')
})
sessionStorage.setItem('strata-intro-seen', '1')
