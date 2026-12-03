import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'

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
