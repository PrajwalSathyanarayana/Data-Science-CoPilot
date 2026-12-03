import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { THEME_KEY } from '@/lib/theme'
import { renderAt } from '@/test/render'

describe('light and dark', () => {
  it('switches the whole page and remembers the choice', async () => {
    renderAt('/')
    const button = screen.getByRole('button', { name: 'Switch to light mode' })
    await userEvent.click(button)
    expect(document.documentElement).toHaveAttribute('data-theme', 'light')
    expect(localStorage.getItem(THEME_KEY)).toBe('light')
    await userEvent.click(screen.getByRole('button', { name: 'Switch to dark mode' }))
    expect(document.documentElement).toHaveAttribute('data-theme', 'dark')
    expect(localStorage.getItem(THEME_KEY)).toBe('dark')
  })

  it('starts from the mode already applied to the page', () => {
    document.documentElement.setAttribute('data-theme', 'light')
    renderAt('/')
    expect(screen.getByRole('button', { name: 'Switch to dark mode' })).toBeInTheDocument()
  })
})

describe('the top bar', () => {
  it('opens and closes the phone menu', async () => {
    renderAt('/')
    const menu = screen.getByRole('button', { name: 'Menu' })
    expect(menu).toHaveAttribute('aria-expanded', 'false')
    await userEvent.click(menu)
    expect(menu).toHaveAttribute('aria-expanded', 'true')
    const list = screen.getByRole('navigation', { name: 'Menu' })
    expect(within(list).getByRole('link', { name: 'Privacy and Terms' })).toHaveAttribute('href', '/legal')
    await userEvent.click(within(list).getByRole('link', { name: 'My reports' }))
    expect(screen.queryByRole('navigation', { name: 'Menu' })).not.toBeInTheDocument()
  })

  it('marks only the page you are on as current', () => {
    renderAt('/')
    const main = screen.getByRole('navigation', { name: 'Main' })
    expect(within(main).getByRole('link', { name: 'Sample reports' })).not.toHaveAttribute('aria-current')
    expect(within(main).getByRole('link', { name: 'My reports' })).not.toHaveAttribute('aria-current')
  })

  it('marks My reports as current on its page', () => {
    renderAt('/reports')
    const main = screen.getByRole('navigation', { name: 'Main' })
    expect(within(main).getByRole('link', { name: 'My reports' })).toHaveAttribute('aria-current', 'page')
  })

  it('offers a way to skip straight to the content', () => {
    renderAt('/')
    expect(screen.getByRole('link', { name: 'Skip to content' })).toHaveAttribute('href', '#main')
  })
})

describe('addresses', () => {
  it.each([
    ['/', "Upload a spreadsheet. Get an analyst's report."],
    ['/reports', 'My reports'],
    ['/account', 'Account'],
    ['/no-such-page', "There's nothing here"],
  ])('%s shows its page', (path, heading) => {
    renderAt(path)
    expect(screen.getByRole('heading', { level: 1, name: heading })).toBeInTheDocument()
  })

  it.each([
    ['/reports', 'My reports - Strata'],
    ['/account', 'Account - Strata'],
    ['/signin', 'Sign in - Strata'],
    ['/signin?mode=signup', 'Create account - Strata'],
    ['/analyze', 'Set up an analysis - Strata'],
    ['/no-such-page', 'Page not found - Strata'],
  ])('%s names the browser tab', (path, title) => {
    renderAt(path)
    expect(document.title).toBe(title)
  })
})
