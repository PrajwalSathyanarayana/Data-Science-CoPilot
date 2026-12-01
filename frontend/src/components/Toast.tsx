import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'

// A short message that slides up at the bottom of the screen for 4 seconds ("report.pdf downloading",
// "weather.csv deleted"). Screen readers hear it too.

const SHOW_MS = 4000

export function useToast(): [ReactNode, (text: string) => void] {
  const [text, setText] = useState('')
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  useEffect(() => () => clearTimeout(timer.current), [])

  const say = useCallback((next: string) => {
    clearTimeout(timer.current)
    setText(next)
    timer.current = setTimeout(() => setText(''), SHOW_MS)
  }, [])

  const toast = text ? (
    <div
      role="status"
      className="toast-in fixed bottom-7 left-1/2 z-50 flex max-w-[calc(100vw-48px)] -translate-x-1/2 items-center gap-2.5 rounded-xl bg-text px-4 py-3 text-[15px] font-medium text-bg shadow-2xl"
    >
      {text}
    </div>
  ) : null
  return [toast, say]
}
