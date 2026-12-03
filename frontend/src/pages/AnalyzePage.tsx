import { useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { startAnalysis, useUsage } from '@/api/analyze'
import { ApiError } from '@/api/client'
import { useSiteStatus } from '@/api/site'
import { CountStepper } from '@/features/analyze/CountStepper'
import { LimitNotice } from '@/features/analyze/LimitNotice'
import { QuestionList } from '@/features/analyze/QuestionList'
import { AUTO, TargetPicker } from '@/features/analyze/TargetPicker'
import { settingsFrom } from '@/features/analyze/settings'
import { BotCheck, type BotCheckHandle } from '@/features/auth/BotCheck'
import { useAuth } from '@/features/auth/context'
import { clearPreview, loadPreview } from '@/features/upload/previewStore'
import { usePageTitle } from '@/lib/pageTitle'

const PREVIEW_GONE_STATUS = 404

// Set up the analysis: what to predict, the questions this file needs, how much to suggest, then start it.
export function AnalyzePage() {
  const [preview] = useState(loadPreview)
  const [target, setTarget] = useState(AUTO)
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [hypotheses, setHypotheses] = useState(3)
  const [models, setModels] = useState(3)
  const [submitting, setSubmitting] = useState(false)
  const [failure, setFailure] = useState<ApiError | null>(null)
  const [captcha, setCaptcha] = useState<string | null>(null) // the bot check, for becoming a guest
  const botCheck = useRef<BotCheckHandle>(null)
  const auth = useAuth()
  const usage = useUsage()
  const site = useSiteStatus()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  usePageTitle(preview ? `Set up ${preview.dataset_name} - Strata` : 'Set up an analysis - Strata')

  if (!preview) {
    return (
      <section className="mx-auto flex max-w-[620px] flex-col items-start gap-4 px-6 py-20">
        <h1 className="m-0 text-3xl font-bold">Choose a file first</h1>
        <p className="m-0 text-muted">
          Pick a CSV or Excel file on the home page, and Strata will check it before you set up the analysis.
        </p>
        <Link
          to="/"
          className="inline-flex min-h-11 items-center rounded-[10px] bg-primary px-5 font-semibold text-on-primary no-underline"
        >
          Choose a file
        </Link>
      </section>
    )
  }

  const unanswered = preview.questions.filter((q) => !answers[q.setting]).length
  // Someone not signed in becomes a guest on Analyse, and Supabase wants the bot check's token for that. The
  // token takes a few seconds to arrive, so the button waits for it instead of failing.
  const needsBotCheck = auth.enabled && auth.viewer === 'none'
  const checking = needsBotCheck && Boolean(import.meta.env.VITE_TURNSTILE_SITE_KEY) && !captcha
  // A limit known before anything is sent: the site is paused, or the signed-in person has used their reports
  const known =
    site.data?.paused && site.data.banner
      ? { message: site.data.banner, reason: 'site_paused' }
      : usage.data && !usage.data.can_start && usage.data.message
        ? { message: usage.data.message, reason: usage.data.reason }
        : null
  const limit = failure?.status === 429 ? { message: failure.message, reason: failure.reason } : known

  async function analyse() {
    setSubmitting(true)
    setFailure(null)
    try {
      const token = await auth.getToken({ becomeGuest: true, captchaToken: captcha ?? undefined })
      const started = await startAnalysis(preview!.preview_id, settingsFrom(target, answers, hypotheses, models), token)
      clearPreview()
      void queryClient.invalidateQueries({ queryKey: ['usage'] })
      navigate(`/reports/${started.report_id}`)
    } catch (error) {
      botCheck.current?.reset() // a token works only once, so a retry needs a fresh one
      setFailure(
        error instanceof ApiError ? error : new ApiError(0, error instanceof Error ? error.message : String(error)),
      )
      setSubmitting(false)
    }
  }

  const allowance = !auth.enabled
    ? null
    : usage.data && !usage.data.is_guest && usage.data.reports_left_today !== null
      ? `You have ${usage.data.reports_left_today} left today and ${usage.data.reports_left_this_month} this month.`
      : 'This uses your free guest report. Sign up for 2 a day and 10 a month.'

  return (
    <div className="mx-auto flex max-w-[880px] flex-col gap-7 px-6 pt-12 pb-24">
      <Link to="/" className="inline-flex min-h-11 w-fit items-center text-sm">
        Choose a different file
      </Link>

      <section
        aria-labelledby="file-title"
        className="flex flex-wrap items-center justify-between gap-4 rounded-[14px] border border-line bg-surface px-5.5 py-5"
      >
        <div className="flex flex-col gap-1.5">
          <h1 id="file-title" className="m-0 font-mono text-[22px] font-bold">
            {preview.dataset_name}
          </h1>
          <p className="m-0 text-[15px] text-muted">
            {preview.rows.toLocaleString()} rows · {preview.columns.toLocaleString()} columns
          </p>
        </div>
        <p className="m-0 max-w-[280px] text-[13px] text-faint">
          Kept for 1 hour while you choose, then deleted if you don't start.
        </p>
        {preview.loading_notes.map((note) => (
          <p
            key={note}
            className="m-0 w-full rounded-[10px] border border-line bg-surface-2 px-3 py-2.5 text-sm text-text-2"
          >
            Read from your file: {note}
          </p>
        ))}
      </section>

      <TargetPicker targets={preview.targets} value={target} onChange={setTarget} />
      <QuestionList
        questions={preview.questions}
        answers={answers}
        onAnswer={(s, o) => setAnswers((a) => ({ ...a, [s]: o }))}
      />

      <section aria-labelledby="count-title" className="flex flex-col gap-3.5">
        <div className="flex flex-col gap-1.5">
          <h2 id="count-title" className="m-0 text-xl font-semibold">
            How much to suggest
          </h2>
          <p className="m-0 text-[15px] text-muted">
            Up to this many, 1 to 10 each. Strata keeps only suggestions that pass its checks against your file, so the
            report may show fewer.
          </p>
        </div>
        <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,260px),1fr))] gap-3">
          <CountStepper
            label="Hypotheses to test, up to"
            noun="hypotheses"
            value={hypotheses}
            onChange={setHypotheses}
          />
          <CountStepper label="Models to try, up to" noun="models" value={models} onChange={setModels} />
        </div>
      </section>

      <div className="flex flex-col gap-4 border-t border-line pt-6">
        {failure && failure.status !== 429 && (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-bad-line bg-bad-bg px-4 py-3 text-[15px] text-bad"
          >
            <span>{failure.message}</span>
            {failure.status === PREVIEW_GONE_STATUS && (
              <Link to="/" onClick={clearPreview} className="font-semibold">
                Choose the file again
              </Link>
            )}
          </div>
        )}
        {limit ? (
          <LimitNotice message={limit.message} reason={limit.reason} />
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-4">
            <p className="m-0 max-w-[460px] text-sm text-muted">
              {unanswered > 0 ? `Answer the question${unanswered > 1 ? 's' : ''} above to continue.` : allowance}
            </p>
            {needsBotCheck && <BotCheck ref={botCheck} onToken={setCaptcha} />}
            <button
              type="button"
              onClick={() => void analyse()}
              disabled={submitting || checking || unanswered > 0}
              className="inline-flex min-h-12 items-center rounded-[10px] bg-primary px-6.5 text-base font-semibold text-on-primary disabled:opacity-60"
            >
              {submitting ? 'Starting...' : checking ? 'Checking your browser...' : 'Analyse'}
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
