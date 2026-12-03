import { useState } from 'react'
import { Link, NavLink } from 'react-router'

import { useAuth } from '@/features/auth/context'

import { Logo } from './Logo'
import { ThemeToggle } from './ThemeToggle'

const LINKS = [
  { to: '/#samples', label: 'Sample reports' },
  { to: '/reports', label: 'My reports' },
]

const linkClass = ({ isActive }: { isActive: boolean }) =>
  `inline-flex min-h-11 items-center rounded-lg px-3 text-[15px] font-medium no-underline ${
    isActive ? 'bg-raised text-text' : 'text-muted hover:text-text'
  }`

// The top bar on every page. On narrow screens the page links fold into a menu button.
export function Header() {
  const [menuOpen, setMenuOpen] = useState(false)
  const auth = useAuth()

  return (
    <header className="border-b border-line bg-bg">
      <div className="mx-auto flex min-h-[68px] max-w-[1200px] items-center gap-5 px-4">
        <Link to="/" aria-label="Strata home" className="flex min-h-11 items-center no-underline">
          <Logo />
        </Link>
        <nav aria-label="Main" className="hidden flex-wrap gap-1.5 sm:flex">
          {/* A jump to the home page's samples section, so never shown as the current page */}
          <Link to="/#samples" className={linkClass({ isActive: false })}>
            Sample reports
          </Link>
          <NavLink to="/reports" className={linkClass} end>
            My reports
          </NavLink>
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <ThemeToggle />
          {auth.viewer === 'guest' && (
            <>
              <span className="hidden min-h-11 items-center rounded-[10px] border border-line-strong px-4 text-[15px] font-medium text-muted sm:inline-flex">
                Guest
              </span>
              <Link
                to="/signin?mode=signup"
                className="inline-flex min-h-11 items-center rounded-[10px] bg-primary px-4 text-[15px] font-semibold text-on-primary no-underline"
              >
                Sign up
              </Link>
            </>
          )}
          {auth.viewer === 'account' && (
            <Link
              to="/account"
              className="inline-flex min-h-11 items-center rounded-[10px] border border-line-strong px-4 text-[15px] font-medium text-text no-underline hover:bg-raised"
            >
              Account
            </Link>
          )}
          {auth.viewer === 'none' && (
            <Link
              to="/signin"
              className="inline-flex min-h-11 items-center rounded-[10px] border border-line-strong px-4 text-[15px] font-medium text-text no-underline hover:bg-raised"
            >
              Sign in
            </Link>
          )}
          <button
            type="button"
            onClick={() => setMenuOpen((open) => !open)}
            aria-label="Menu"
            aria-expanded={menuOpen}
            aria-controls="site-menu"
            className="flex size-11 items-center justify-center rounded-[10px] border border-line-strong text-text-2 sm:hidden"
          >
            <svg
              width="20"
              height="20"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
              aria-hidden="true"
            >
              <path d={menuOpen ? 'M6 6l12 12M18 6L6 18' : 'M4 7h16M4 12h16M4 17h16'} />
            </svg>
          </button>
        </div>
      </div>
      {menuOpen && (
        <nav id="site-menu" aria-label="Menu" className="flex flex-col border-t border-line px-4 pt-2 pb-3.5 sm:hidden">
          {[...LINKS, { to: '/legal', label: 'Privacy and Terms' }].map((l) => (
            <Link
              key={l.to}
              to={l.to}
              onClick={() => setMenuOpen(false)}
              className="flex min-h-12 items-center border-b border-line px-2 text-base font-medium text-text no-underline"
            >
              {l.label}
            </Link>
          ))}
        </nav>
      )}
    </header>
  )
}
