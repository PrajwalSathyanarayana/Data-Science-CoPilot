import { useRef, useState, type DragEvent } from 'react'
import { useNavigate } from 'react-router'

import { ApiError } from '@/api/client'
import type { FilePreview } from '@/api/schemas'
import { fileProblem, uploadForPreview } from '@/api/upload'

import { savePreview } from './previewStore'

type State =
  | { kind: 'idle' }
  | { kind: 'dragging' }
  | { kind: 'uploading'; name: string; percent: number }
  | { kind: 'checked'; preview: FilePreview }
  | { kind: 'error'; message: string }

// The upload area on the home page: drop or choose a file, see it upload, then go on to set up the analysis.
// Problems the browser can see (wrong type, empty, too big) are caught before anything is sent.
export function UploadCard() {
  const [state, setState] = useState<State>({ kind: 'idle' })
  const input = useRef<HTMLInputElement>(null)
  const navigate = useNavigate()

  async function start(file: File) {
    const problem = fileProblem(file)
    if (problem) {
      setState({ kind: 'error', message: problem })
      return
    }
    setState({ kind: 'uploading', name: file.name, percent: 0 })
    try {
      const preview = await uploadForPreview(file, (percent) =>
        setState((s) => (s.kind === 'uploading' ? { ...s, percent } : s)),
      )
      savePreview(preview)
      setState({ kind: 'checked', preview })
    } catch (error) {
      setState({ kind: 'error', message: error instanceof ApiError ? error.message : String(error) })
    }
  }

  function onDrop(event: DragEvent) {
    event.preventDefault()
    const file = event.dataTransfer.files[0]
    if (file) void start(file)
    else setState({ kind: 'idle' })
  }

  const dragging = state.kind === 'dragging'
  const failed = state.kind === 'error'
  const zone = dragging ? 'border-primary bg-good-bg' : failed ? 'border-bad-line' : 'border-line-strong'

  return (
    <div className="flex flex-col gap-4 rounded-2xl border border-line bg-surface p-6">
      <div
        onDragOver={(e) => {
          e.preventDefault()
          if (!dragging) setState({ kind: 'dragging' })
        }}
        onDragLeave={() => setState({ kind: 'idle' })}
        onDrop={onDrop}
        data-testid="drop-zone"
        className={`flex flex-col items-center gap-3.5 rounded-xl border-[1.5px] border-dashed px-6 py-9 text-center transition-colors ${zone}`}
      >
        <input
          ref={input}
          type="file"
          accept=".csv,.xlsx,.xls"
          aria-label="Choose a CSV or Excel file"
          className="sr-only"
          onChange={(e) => {
            const file = e.target.files?.[0]
            if (file) void start(file)
            e.target.value = '' // choosing the same file again still counts
          }}
        />

        {(state.kind === 'idle' || state.kind === 'dragging') && (
          <>
            <svg
              width="40"
              height="40"
              viewBox="0 0 24 24"
              fill="none"
              stroke="var(--primary)"
              strokeWidth="1.6"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="M12 16V4" />
              <path d="M7 9l5-5 5 5" />
              <path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" />
            </svg>
            <p className="m-0 text-[17px] font-semibold">
              {dragging ? 'Drop it to upload' : 'Drop a CSV or Excel file here'}
            </p>
            <button
              type="button"
              onClick={() => input.current?.click()}
              className="inline-flex min-h-11 items-center rounded-[10px] bg-primary px-5.5 text-[15px] font-semibold text-on-primary"
            >
              Choose a file
            </button>
            <p className="m-0 text-[13px] text-faint">CSV, XLSX or XLS, up to 50 MB</p>
          </>
        )}

        {state.kind === 'uploading' && (
          <>
            <p className="m-0 font-mono text-base font-semibold">{state.name}</p>
            <div
              role="progressbar"
              aria-label="Upload progress"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={state.percent}
              className="h-2 w-full max-w-80 overflow-hidden rounded bg-line"
            >
              <div className="h-full bg-primary transition-[width]" style={{ width: `${state.percent}%` }} />
            </div>
            <p aria-live="polite" className="m-0 text-sm text-muted">
              {state.percent < 100 ? `Uploading, ${state.percent}%` : 'Checking the file...'}
            </p>
          </>
        )}

        {state.kind === 'checked' && (
          <>
            <p className="m-0 font-mono text-base font-semibold">{state.preview.dataset_name}</p>
            <p aria-live="polite" className="m-0 text-sm text-muted">
              Checked: {state.preview.rows.toLocaleString()} rows and {state.preview.columns.toLocaleString()} columns,
              ready to set up.
            </p>
            <button
              type="button"
              onClick={() => navigate('/analyze')}
              className="inline-flex min-h-11 items-center rounded-[10px] bg-primary px-5.5 text-[15px] font-semibold text-on-primary"
            >
              Continue
            </button>
          </>
        )}

        {state.kind === 'error' && (
          <>
            <svg
              width="36"
              height="36"
              viewBox="0 0 24 24"
              fill="none"
              stroke="var(--danger)"
              strokeWidth="1.7"
              strokeLinecap="round"
              aria-hidden="true"
            >
              <circle cx="12" cy="12" r="9" />
              <path d="M12 7v6M12 16.5v.5" />
            </svg>
            <p role="alert" className="m-0 max-w-96 leading-relaxed text-bad">
              {state.message}
            </p>
            <button
              type="button"
              onClick={() => {
                setState({ kind: 'idle' })
                input.current?.click()
              }}
              className="inline-flex min-h-11 items-center rounded-[10px] border border-line-strong bg-raised px-5 text-[15px] font-medium"
            >
              Choose another file
            </button>
          </>
        )}
      </div>
      <p className="m-0 text-sm leading-relaxed text-muted">
        Your first report is free as a guest, no sign-up needed. With an account you get 2 a day and 10 a month.
      </p>
      <p className="m-0 flex items-start gap-2 text-sm leading-relaxed text-muted">
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
          aria-hidden="true"
          className="mt-px shrink-0"
        >
          <rect x="5" y="11" width="14" height="9" rx="2" />
          <path d="M8 11V8a4 4 0 0 1 8 0v3" />
        </svg>
        Your file is deleted as soon as the analysis finishes. We keep the report, not your data.
      </p>
    </div>
  )
}
