import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterAll, afterEach, beforeAll, vi } from 'vitest'

import { resetPlotly } from './fakePlotly'
import { server } from './server'

// jsdom can't draw charts: every test gets the recording stand-in instead of the real library
vi.mock('@/features/report/plotly', async () => {
  const { fakePlotly } = await import('./fakePlotly')
  return { loadPlotly: async () => fakePlotly }
})

// Requests the tests didn't plan for fail loudly instead of reaching anything real
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))
afterAll(() => server.close())

// Each test starts from a clean page: dark theme, nothing saved, the opening animation already seen, default API
afterEach(() => {
  cleanup()
  server.resetHandlers()
  resetPlotly()
  localStorage.clear()
  sessionStorage.clear()
  sessionStorage.setItem('strata-intro-seen', '1')
  document.documentElement.setAttribute('data-theme', 'dark')
})
sessionStorage.setItem('strata-intro-seen', '1')
