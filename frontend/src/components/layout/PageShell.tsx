import { Outlet } from 'react-router'

import { Footer } from './Footer'
import { Header } from './Header'
import { SiteBanner } from './SiteBanner'

// The frame every page sits in: a skip link for keyboard users, the top bar, the page, the footer.
export function PageShell() {
  return (
    <div className="flex min-h-screen flex-col bg-bg text-text">
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <SiteBanner />
      <Header />
      <main id="main" tabIndex={-1} className="flex-1 outline-none">
        <Outlet />
      </main>
      <Footer />
    </div>
  )
}
