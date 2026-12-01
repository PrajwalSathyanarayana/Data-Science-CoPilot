import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'

import type { FilePreview } from '@/api/schemas'

// A stand-in for the Strata API in tests. Each test adds the answers it needs with server.use(...); by default
// the site has no banner.
export const server = setupServer(
  http.get('*/api/site', () => HttpResponse.json({ warning: false, paused: false, banner: null })),
)

// A real file check's answer for weather_ddmm.csv (from POST /api/preview)
export const WEATHER_PREVIEW: FilePreview = {
  preview_id: '190237f399c54795bf8e798a37286f0f',
  dataset_name: 'weather_ddmm.csv',
  rows: 340,
  columns: 5,
  expires_at: '2026-12-01T00:05:46.419460Z',
  targets: [
    { column: 'station', level: 'ok', problem_type: 'Classification', reason: 'has 2 values', warnings: [] },
    { column: 'observed_on', level: 'blocked', problem_type: null, reason: 'holds dates', warnings: [] },
  ],
  questions: [],
  loading_notes: [],
}
