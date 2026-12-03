import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it, vi } from 'vitest'

import { renderAt } from '@/test/render'
import { server } from '@/test/server'

describe('the home page', () => {
  it('links each of the four samples to its report', () => {
    renderAt('/')
    const links = screen.getAllByRole('link', { name: 'Open report' }).map((a) => a.getAttribute('href'))
    expect(links).toEqual([
      '/samples/hospital-readmissions',
      '/samples/online-orders',
      '/samples/city-energy-daily',
      '/samples/customer-usage',
    ])
  })

  it('has the sections in reading order', () => {
    renderAt('/')
    const headings = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)
    expect(headings).toEqual(['See it on sample data', 'How it works', 'Why you can trust the numbers'])
  })

  it('scrolls to the samples when Sample reports is clicked from another page, and again on a second click', async () => {
    const scrolled: string[] = []
    // jsdom has no scrolling, so record which section the page asks to bring into view
    Element.prototype.scrollIntoView = vi.fn(function (this: Element) {
      if (this.id === 'samples') scrolled.push(this.id)
    })
    sessionStorage.setItem('strata-intro-seen', '1')
    renderAt('/legal')
    const header = within(screen.getByRole('navigation', { name: 'Main' }))
    await userEvent.click(header.getByRole('link', { name: 'Sample reports' }))
    await waitFor(() => expect(scrolled).toEqual(['samples']))
    await userEvent.click(header.getByRole('link', { name: 'Sample reports' }))
    await waitFor(() => expect(scrolled).toEqual(['samples', 'samples']))
    delete (Element.prototype as Partial<Element>).scrollIntoView
  })
})

describe('the opening animation', () => {
  it('plays on the first visit and can be skipped', async () => {
    sessionStorage.clear()
    renderAt('/')
    const intro = screen.getByRole('button', { name: /Select anywhere to skip/ })
    await userEvent.click(intro)
    expect(screen.queryByRole('button', { name: /Select anywhere to skip/ })).not.toBeInTheDocument()
  })

  it('does not play again in the same visit', () => {
    renderAt('/')
    expect(screen.queryByRole('button', { name: /Select anywhere to skip/ })).not.toBeInTheDocument()
  })
})

describe('the site banner', () => {
  it('shows the notice when the budget is used up', async () => {
    const paused =
      'Strata has reached its free limit for this month. New analyses reopen on the 1st; your reports and downloads still work.'
    server.use(http.get('*/api/site', () => HttpResponse.json({ warning: true, paused: true, banner: paused })))
    renderAt('/')
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent(paused))
  })

  it('shows nothing when there is nothing to say', async () => {
    renderAt('/')
    await waitFor(() => expect(screen.queryByText(/free limit/)).not.toBeInTheDocument())
  })
})
