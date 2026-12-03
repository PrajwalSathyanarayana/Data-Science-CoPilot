import os from 'node:os'
import path from 'node:path'

import { defineConfig, devices } from '@playwright/test'

// Browser tests: the real website and the real server, clicked through in Chromium. The server runs with a
// stand-in for Claude that declines every request (STRATA_FAKE_AI=1), so a report is built from the tools' own
// findings and nothing is spent. Sign-in is off on both sides (no Supabase settings), whatever the local .env
// files say, and reports go to a temporary folder, never the real reports folder. Own ports, so a running
// development server is never reused by mistake.

const API_PORT = 5391
const WEB_PORT = 5392
const scratch = path.join(os.tmpdir(), 'strata-browser-tests')

export default defineConfig({
  testDir: './e2e',
  timeout: 120_000, // one test waits for a whole analysis
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1, // the server runs one analysis at a time; one test at a time keeps timings steady
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['github'], ['list']] : 'list',
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    trace: 'retain-on-failure',
    acceptDownloads: true,
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      command: `${process.env.PYTHON ?? 'python'} -m uvicorn backend.app:app --port ${API_PORT}`,
      cwd: '..',
      url: `http://localhost:${API_PORT}/api/health`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        STRATA_FAKE_AI: '1',
        // Empty values win over the .env file's, so the server runs without accounts
        SUPABASE_URL: '',
        SUPABASE_PUBLISHABLE_KEY: '',
        SUPABASE_SECRET_KEY: '',
        SUPABASE_AUTH_HOOK_SECRET: '',
        APP_ENV: 'browser-tests',
        ANTHROPIC_API_KEY: 'not-used-by-the-stand-in',
        DOWNLOAD_SIGNING_KEY: 'browser-tests-only-signing-key',
        REPORTS_DIR: path.join(scratch, 'reports'),
        METRICS_LOG_PATH: path.join(scratch, 'runs.jsonl'),
      },
    },
    {
      // A production build, served as visitors get it (and never clashing with a running development server).
      // Built into the temporary folder, so the project's own dist/ is untouched
      command: `npx vite build --outDir "${path.join(scratch, 'web')}" --emptyOutDir --logLevel warn && npx vite preview --outDir "${path.join(scratch, 'web')}" --port ${WEB_PORT} --strictPort`,
      url: `http://localhost:${WEB_PORT}`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        STRATA_API_URL: `http://localhost:${API_PORT}`,
        VITE_SUPABASE_URL: '',
        VITE_SUPABASE_PUBLISHABLE_KEY: '',
        VITE_TURNSTILE_SITE_KEY: '',
      },
    },
  ],
})
