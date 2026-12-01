import { z } from 'zod'

// What the API answers, checked at runtime. The page's types come from these schemas, so a field the page uses
// is always one the server was checked to send.

// GET /api/site: the banner shown to everyone (no amounts ever leave the server)
export const SiteStatus = z.object({
  warning: z.boolean(),
  paused: z.boolean(),
  banner: z.string().nullable(),
})
export type SiteStatus = z.infer<typeof SiteStatus>

// POST /api/preview: the quick file check, no AI
export const TargetVerdict = z.object({
  column: z.string(),
  level: z.enum(['ok', 'warning', 'blocked']),
  problem_type: z.string().nullable(),
  reason: z.string(),
  warnings: z.array(z.string()),
})
export type TargetVerdict = z.infer<typeof TargetVerdict>

export const FileQuestion = z.object({
  kind: z.enum(['date_order', 'unit']),
  columns: z.array(z.string()),
  prompt: z.string(),
  example: z.string().nullable(),
  setting: z.string(),
  options: z.array(z.string()),
})
export type FileQuestion = z.infer<typeof FileQuestion>

export const FilePreview = z.object({
  preview_id: z.string().regex(/^[0-9a-f]{32}$/),
  dataset_name: z.string(),
  rows: z.number().int().nonnegative(),
  columns: z.number().int().nonnegative(),
  expires_at: z.string(),
  targets: z.array(TargetVerdict),
  questions: z.array(FileQuestion),
  loading_notes: z.array(z.string()),
})
export type FilePreview = z.infer<typeof FilePreview>
