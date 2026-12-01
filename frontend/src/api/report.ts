import { useQuery } from '@tanstack/react-query'
import { useRef } from 'react'
import { z } from 'zod'

import { useAuth } from '@/features/auth/context'

import { authHeader } from './analyze'
import { apiFetch } from './client'

// One report: how its analysis is going (GET /api/status/<id>) and, once done, the public report the page shows.
// The public report never holds how it was made (models, tokens, costs): the server leaves those out.

// The analysis steps in the order the server reports them, as plain words
export const STEPS = [
  'waiting to start',
  'reading the file',
  'looking at the data',
  'planning the analysis',
  'running the analysis tools',
  'drawing the charts',
  'writing insights',
  'checking the findings',
  'suggesting what to test next',
  'writing the notebook',
  'writing the PDF report',
  'saving the report',
] as const

const Category = z.enum([
  'data_quality',
  'target_and_modelling',
  'relationships',
  'unusual_values',
  'over_time',
  'other',
])
export type Category = z.infer<typeof Category>

const Trace = z.record(z.string(), z.unknown())

export const Chart = z.object({
  id: z.string(),
  kind: z.string(), // bar, histogram, scatter, box, line or heatmap today; anything else is drawn as it comes
  title: z.string(),
  caption: z.string(),
  columns: z.array(z.string()).default([]),
  figure: z.object({ data: z.array(Trace), layout: z.record(z.string(), z.unknown()).default({}) }),
  sampled: z.object({ shown: z.number(), of: z.number() }).nullable().optional(),
})
export type Chart = z.infer<typeof Chart>

export const PublicReport = z.object({
  rows: z.number().nullable().optional(),
  columns: z.number().nullable().optional(),
  plan: z.object({
    target_column: z.string().nullable().optional(),
    problem_type: z.string(),
    chosen_by: z.enum(['you', 'strata']).nullable().optional(),
    focus_columns: z.array(z.string()).default([]),
    rationale: z.string(),
    flags: z.array(z.object({ kind: z.string(), column: z.string(), detail: z.string() })).default([]),
    column_labels: z.record(z.string(), z.string()).default({}),
  }),
  findings_kind: z.enum(['insights', 'findings', 'none']),
  insights: z
    .array(
      z.object({
        number: z.number(),
        category: Category,
        category_label: z.string(),
        headline: z.string(),
        detail: z.string(),
        charts: z.array(z.string()).default([]),
        key_finding: z.boolean().default(false),
      }),
    )
    .default([]),
  findings: z.array(z.object({ category: Category, category_label: z.string(), text: z.string() })).default([]),
  show_note: z.boolean().default(false),
  charts: z.array(Chart).default([]),
  suggestions: z
    .object({
      section: z.enum(['models', 'groups']),
      hypotheses: z.array(z.object({ number: z.number(), statement: z.string(), how_to_check: z.string() })),
      models: z.array(
        z.object({ number: z.number(), display_name: z.string(), class_name: z.string(), why: z.string() }),
      ),
      readiness: z.object({
        level: z.enum(['ready', 'cautions', 'not_ready']),
        reasons: z.array(z.string()).default([]),
        cautions: z.array(z.string()).default([]),
      }),
      choose_target_hint: z.boolean().default(false),
      hypotheses_asked: z.number().nullable().optional(),
      models_asked: z.number().nullable().optional(),
    })
    .nullable()
    .optional(),
  loading_notes: z.array(z.string()).default([]),
  pdf_available: z.boolean().default(false),
})
export type PublicReport = z.infer<typeof PublicReport>

export const ReportStatus = z.object({
  report_id: z.string(),
  status: z.enum(['queued', 'running', 'done', 'failed']),
  step: z.string().nullable().optional(),
  dataset_name: z.string().nullable().optional(),
  created_at: z.string(),
  finished_at: z.string().nullable().optional(),
  error: z.string().nullable().optional(),
  expires_at: z.string().nullable().optional(), // guests' reports only
  // Failed reports with accounts on: false when the problem was ours; null until that is decided
  counts_toward_limit: z.boolean().nullable().optional(),
  result: PublicReport.nullable().optional(),
  downloads: z.record(z.string(), z.string()).optional(), // file name -> link that works for an hour
})
export type ReportStatus = z.infer<typeof ReportStatus>

const POLL_MS = 2000
const DECIDING_POLLS = 5 // after a failure, ask a few more times whether it counts

export function fetchStatus(reportId: string, token: string | null) {
  return apiFetch(`/api/status/${encodeURIComponent(reportId)}`, ReportStatus, { headers: authHeader(token) })
}

// The report's status, asked again every 2 seconds until the analysis has finished
export function useReportStatus(reportId: string) {
  const auth = useAuth()
  const decidingPolls = useRef(0)
  return useQuery({
    queryKey: ['report', reportId, auth.viewer],
    enabled: auth.ready,
    queryFn: async () => fetchStatus(reportId, await auth.getToken()),
    refetchInterval: (query) => {
      const data = query.state.data
      if (!data || query.state.error) return false
      if (data.status === 'queued' || data.status === 'running') return POLL_MS
      if (data.status === 'failed' && data.counts_toward_limit === null && decidingPolls.current < DECIDING_POLLS) {
        decidingPolls.current += 1
        return POLL_MS
      }
      return false
    },
  })
}
