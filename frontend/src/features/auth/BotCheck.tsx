import { Turnstile, type TurnstileInstance } from '@marsidev/react-turnstile'
import { forwardRef, useImperativeHandle, useRef } from 'react'

import { useTheme } from '@/lib/theme'

// Cloudflare Turnstile, the bot check Supabase verifies when its CAPTCHA protection is on. Usually invisible; it
// shows a box only when it can't tell. Without VITE_TURNSTILE_SITE_KEY nothing is shown and no token is sent.

export interface BotCheckHandle {
  reset: () => void // a token works once: ask for a fresh one after each try
}

export const BotCheck = forwardRef<BotCheckHandle, { onToken: (token: string | null) => void }>(function BotCheck(
  { onToken },
  ref,
) {
  const theme = useTheme()
  const widget = useRef<TurnstileInstance>(undefined)
  useImperativeHandle(ref, () => ({
    reset: () => {
      onToken(null)
      widget.current?.reset()
    },
  }))
  const siteKey = import.meta.env.VITE_TURNSTILE_SITE_KEY as string | undefined
  if (!siteKey) return null
  return (
    <Turnstile
      ref={widget}
      siteKey={siteKey}
      options={{ theme, size: 'flexible', appearance: 'interaction-only' }}
      onSuccess={(token) => onToken(token)}
      onExpire={() => onToken(null)}
      onError={() => onToken(null)}
    />
  )
})
