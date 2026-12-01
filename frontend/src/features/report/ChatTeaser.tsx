import { useEffect, useState } from 'react'

import chatIcon from '@/assets/brand/chatbot-icon.svg'

// A preview of the chat coming in Strata 2.0: a button that stays in the corner while the page scrolls, opening a
// panel that explains what it will do. Nothing can be typed or sent yet.

export function ChatTeaser() {
  const [open, setOpen] = useState(false)
  // Room at the end of the page, so the button never covers the footer's last line
  useEffect(() => {
    document.body.style.paddingBottom = '88px'
    return () => {
      document.body.style.paddingBottom = ''
    }
  }, [])
  return (
    <>
      {open && (
        <section
          role="dialog"
          aria-labelledby="chat-title"
          className="fixed right-6 bottom-24 z-40 flex w-[min(360px,calc(100vw-48px))] flex-col gap-3 rounded-2xl border border-line-strong bg-surface p-4.5 shadow-2xl"
        >
          <div className="flex items-center gap-2.5">
            <img src={chatIcon} alt="" width={30} height={30} />
            <h2 id="chat-title" className="m-0 flex-1 text-[17px] font-bold">
              Chat with your report
            </h2>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="Close"
              className="flex size-9 items-center justify-center rounded-lg text-text-2 hover:bg-raised"
            >
              <svg
                width="18"
                height="18"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                aria-hidden="true"
              >
                <path d="M6 6l12 12M18 6L6 18" />
              </svg>
            </button>
          </div>
          <span className="self-start rounded-full bg-raised px-2.5 py-0.5 text-xs font-semibold text-band-5">
            Coming in Strata 2.0
          </span>
          <p className="m-0 text-sm leading-relaxed text-text-2">
            Soon you'll be able to ask questions about this report, like "Which finding matters most?" or "Which model
            should I try first?", and get answers drawn from this report's own findings.
          </p>
          <div className="flex gap-2">
            <input
              disabled
              placeholder="Ask about this report"
              aria-label="Ask about this report (coming soon)"
              className="min-h-11 min-w-0 flex-1 cursor-not-allowed rounded-[10px] border border-line-strong bg-bg px-3 text-sm text-faint"
            />
            <button
              type="button"
              disabled
              aria-label="Send (coming soon)"
              className="flex size-11 cursor-not-allowed items-center justify-center rounded-[10px] bg-raised text-faint"
            >
              <svg
                width="18"
                height="18"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d="M5 12h14M13 6l6 6-6 6" />
              </svg>
            </button>
          </div>
        </section>
      )}
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-label="Chat with your report (coming soon)"
        title="Chat with your report (coming soon)"
        className="fixed right-5 bottom-5 z-40 flex size-16 items-center justify-center rounded-[18px] p-0 shadow-2xl"
      >
        <img src={chatIcon} alt="" width={64} height={64} className="block" />
      </button>
    </>
  )
}
