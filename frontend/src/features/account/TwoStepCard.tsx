import type { SupabaseClient } from '@supabase/supabase-js'
import { useEffect, useState } from 'react'

import { authMessage } from '@/features/auth/authErrors'

import { BUTTON } from './buttons'
import { Card } from './parts'

// "Two-step sign-in" with an authenticator app. Turning it on: Supabase makes a new key, shown as a QR code and as
// text; the person scans it and types the app's 6-digit code, which confirms the key. Turning it off removes the
// key (the person already passed the code to get here, since the server refuses password-only sign-ins for them).

type State =
  | { kind: 'loading' }
  | { kind: 'off' }
  | { kind: 'setup'; factorId: string; qr: string; secret: string }
  | { kind: 'on'; factorId: string }

// "JBSWY3DPEHPK3PXP" -> "JBSW Y3DP EHPK 3PXP", easier to type into an app
function grouped(secret: string): string {
  return secret.replace(/(.{4})/g, '$1 ').trim()
}

export function TwoStepCard({ client, onDone }: { client: SupabaseClient; onDone: (message: string) => void }) {
  const [state, setState] = useState<State>({ kind: 'loading' })
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  // Whether it is on, read from Supabase once. Keys left half set up (a tab closed during setup) are removed, so
  // a new setup can start cleanly.
  useEffect(() => {
    let active = true
    void client.auth.mfa.listFactors().then(async ({ data }) => {
      const all = data?.all ?? data?.totp ?? []
      for (const stale of all.filter((f) => f.factor_type === 'totp' && f.status !== 'verified')) {
        await client.auth.mfa.unenroll({ factorId: stale.id })
      }
      const verified = (data?.totp ?? []).find((f) => f.status === 'verified')
      if (active) setState(verified ? { kind: 'on', factorId: verified.id } : { kind: 'off' })
    })
    return () => {
      active = false
    }
  }, [client])

  async function start() {
    setBusy(true)
    setError('')
    setCode('')
    const { data, error: failed } = await client.auth.mfa.enroll({
      factorType: 'totp',
      friendlyName: `Authenticator app ${new Date().toISOString()}`,
    })
    setBusy(false)
    if (failed || !data) setError(authMessage(failed))
    else setState({ kind: 'setup', factorId: data.id, qr: data.totp.qr_code, secret: data.totp.secret })
  }

  async function verify() {
    if (state.kind !== 'setup') return
    if (code.length !== 6) {
      setError('Enter the 6 digits the app shows.')
      return
    }
    setBusy(true)
    const { error: failed } = await client.auth.mfa.challengeAndVerify({ factorId: state.factorId, code })
    setBusy(false)
    if (failed) {
      setError(authMessage(failed))
      setCode('')
    } else {
      setState({ kind: 'on', factorId: state.factorId })
      onDone('Two-step sign-in is on')
    }
  }

  async function cancel() {
    if (state.kind !== 'setup') return
    setBusy(true)
    await client.auth.mfa.unenroll({ factorId: state.factorId })
    setBusy(false)
    setError('')
    setState({ kind: 'off' })
  }

  async function turnOff() {
    if (state.kind !== 'on') return
    setBusy(true)
    setError('')
    const { error: failed } = await client.auth.mfa.unenroll({ factorId: state.factorId })
    setBusy(false)
    if (failed) {
      setError(authMessage(failed))
    } else {
      setState({ kind: 'off' })
      onDone('Two-step sign-in is off')
    }
  }

  const on = state.kind === 'on'
  const badge = (
    <span
      className={`rounded-full px-2.5 py-1 text-[13px] font-semibold ${on ? 'bg-good-bg text-good' : 'bg-line text-text-2'}`}
    >
      {on ? 'On' : 'Off'}
    </span>
  )

  return (
    <Card id="mfa" title="Two-step sign-in" action={state.kind === 'loading' ? undefined : badge}>
      <p className="-mt-2.5 m-0 text-sm text-muted">
        After your password, enter a 6-digit code from an authenticator app (Google Authenticator, Microsoft
        Authenticator, 1Password and others).
      </p>

      {state.kind === 'off' && (
        <button type="button" onClick={() => void start()} disabled={busy} className={`${BUTTON.primary} self-start`}>
          {busy ? 'Please wait...' : 'Turn on'}
        </button>
      )}

      {state.kind === 'setup' && (
        <>
          <ol className="m-0 flex flex-col gap-3.5 pl-5 text-[15px] leading-normal text-text-2">
            <li>
              Scan this code with your authenticator app.
              <div className="mt-2.5 flex flex-wrap items-center gap-4">
                <img
                  src={state.qr}
                  alt="QR code for your authenticator app"
                  width={140}
                  height={140}
                  className="rounded-[10px] bg-white p-2.5"
                />
                <span className="max-w-[300px] text-[13px] text-muted">
                  Can't scan it? Type this key into the app instead:{' '}
                  <code className="text-[13px] text-text">{grouped(state.secret)}</code>
                </span>
              </div>
            </li>
            <li>
              <label className="flex flex-col gap-1.5">
                Enter the 6-digit code the app shows
                <input
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  value={code}
                  onChange={(e) => {
                    setCode(e.target.value.replace(/\D/g, '').slice(0, 6))
                    setError('')
                  }}
                  className="min-h-11 max-w-[180px] rounded-[10px] border border-line-strong bg-bg px-3 font-mono text-lg tracking-[0.3em] text-text"
                />
              </label>
            </li>
          </ol>
          {error && (
            <p role="alert" className="m-0 text-sm text-danger">
              {error}
            </p>
          )}
          <div className="flex flex-wrap gap-2.5">
            <button type="button" onClick={() => void verify()} disabled={busy} className={BUTTON.primary}>
              {busy ? 'Checking...' : 'Verify and turn on'}
            </button>
            <button type="button" onClick={() => void cancel()} disabled={busy} className={BUTTON.plain}>
              Cancel
            </button>
          </div>
        </>
      )}

      {state.kind === 'on' && (
        <>
          <p className="m-0 text-sm text-good">On. You'll be asked for a code each time you sign in on a new device.</p>
          <button type="button" onClick={() => void turnOff()} disabled={busy} className={`${BUTTON.plain} self-start`}>
            {busy ? 'Please wait...' : 'Turn off'}
          </button>
        </>
      )}

      {state.kind !== 'setup' && error && (
        <p role="alert" className="m-0 text-sm text-danger">
          {error}
        </p>
      )}
    </Card>
  )
}
