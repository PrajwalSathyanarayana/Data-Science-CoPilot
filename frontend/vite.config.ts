/// <reference types="vitest/config" />
import { fileURLToPath, URL } from 'node:url'

import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, searchForWorkspaceRoot } from 'vite'

// The Strata website. In development, /api is passed to the FastAPI server on port 5000 (or STRATA_API_URL), so
// the page and the API share one address and no cross-site settings are needed.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  server: {
    port: 5173,
    // The Legal page reads the committed legal/ files, which sit outside this folder
    fs: { allow: [searchForWorkspaceRoot(process.cwd()), '../legal'] },
    proxy: { '/api': process.env.STRATA_API_URL ?? 'http://localhost:5000' },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'], // the browser tests in e2e/ run with Playwright, not here
    // Tests never use the settings in a local .env file: they run the same on every machine and in CI
    env: { VITE_SUPABASE_URL: '', VITE_SUPABASE_PUBLISHABLE_KEY: '', VITE_TURNSTILE_SITE_KEY: '' },
    css: false,
  },
})
