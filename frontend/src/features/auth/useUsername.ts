import { useEffect, useState } from 'react'

import { checkUsername } from '@/api/usernames'
import { USERNAME_RULE } from '@/lib/passwordRules'

// Whether the username typed so far can be chosen, asked once typing pauses. `ignore` is the person's own
// current username (on the account page), which is always fine.

export type UsernameState =
  { status: 'idle' } | { status: 'checking' } | { status: 'available' } | { status: 'unavailable'; reason: string }

const PAUSE_MS = 400

export function useUsernameState(username: string, ignore?: string): UsernameState {
  const [state, setState] = useState<UsernameState>({ status: 'idle' })
  const wanted = username.trim()
  const skip = !USERNAME_RULE.test(wanted) || (ignore !== undefined && wanted.toLowerCase() === ignore.toLowerCase())

  useEffect(() => {
    if (skip) return
    const controller = new AbortController()
    const timer = setTimeout(() => {
      setState({ status: 'checking' })
      checkUsername(wanted, controller.signal)
        .then((answer) =>
          setState(
            answer.available
              ? { status: 'available' }
              : { status: 'unavailable', reason: answer.reason ?? 'That username is taken. Try another.' },
          ),
        )
        // Can't ask right now: saving the profile still checks
        .catch(() => !controller.signal.aborted && setState({ status: 'idle' }))
    }, PAUSE_MS)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [wanted, skip])

  return skip ? { status: 'idle' } : state
}

export function usernameProblem(username: string, state: UsernameState): string | null {
  const value = username.trim()
  if (!value) return 'Choose a username.'
  if (!USERNAME_RULE.test(value)) return 'Use 3 to 30 letters, digits or underscores.'
  if (state.status === 'unavailable') return state.reason
  return null
}
