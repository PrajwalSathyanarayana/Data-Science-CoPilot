import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { useAuth } from '@/features/auth/context'

const ITEM =
  'flex min-h-11 w-full items-center rounded-lg px-3 text-left text-[15px] font-medium text-text no-underline hover:bg-raised disabled:opacity-60'

// The Account button in the top bar: a small menu with the account settings and signing out of this browser.
// It closes on a click elsewhere, on Escape, and when one of its items is chosen.
export function AccountMenu() {
  const auth = useAuth()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [signingOut, setSigningOut] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open) return
    const onClick = (event: MouseEvent) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false)
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      setOpen(false)
      button.current?.focus()
    }
    document.addEventListener('mousedown', onClick)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onClick)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  // Signs out here only (other devices stay signed in), forgets what was loaded for this person, and goes home
  async function signOut() {
    if (!auth.client) return
    setSigningOut(true)
    await auth.client.auth.signOut({ scope: 'local' })
    queryClient.clear()
    setSigningOut(false)
    setOpen(false)
    navigate('/', { replace: true })
  }

  return (
    <div ref={box} className="relative">
      <button
        ref={button}
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-controls="account-menu"
        className="inline-flex min-h-11 items-center gap-1.5 rounded-[10px] border border-line-strong px-4 text-[15px] font-medium text-text hover:bg-raised"
      >
        Account
        <svg
          width="14"
          height="14"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          aria-hidden="true"
        >
          <path d={open ? 'M6 15l6-6 6 6' : 'M6 9l6 6 6-6'} />
        </svg>
      </button>
      {open && (
        <div
          id="account-menu"
          className="absolute right-0 z-40 mt-2 flex w-52 flex-col gap-1 rounded-xl border border-line bg-surface p-1.5 shadow-lg"
        >
          <Link to="/account" onClick={() => setOpen(false)} className={ITEM}>
            Account settings
          </Link>
          <button type="button" onClick={() => void signOut()} disabled={signingOut} className={ITEM}>
            {signingOut ? 'Signing out...' : 'Sign out'}
          </button>
        </div>
      )}
    </div>
  )
}
