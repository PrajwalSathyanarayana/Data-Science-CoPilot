import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

// Each test starts from a clean page: dark theme, nothing saved
afterEach(() => {
  cleanup()
  localStorage.clear()
  document.documentElement.setAttribute('data-theme', 'dark')
})
