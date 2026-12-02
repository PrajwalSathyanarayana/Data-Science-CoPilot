import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { Auth } from '@/features/auth/context'
import { authWith, fakeSupabase, type FakeSetup } from '@/test/fakeSupabase'
import { OPEN_MODE, renderAt } from '@/test/render'
import { server } from '@/test/server'

// The account page against a stand-in for Supabase and the API: what each card shows, what it sends, and where
// people end up after signing out or deleting the account

const PRIYA = { id: 'user-1', email: 'priya@example.com', user_metadata: {} }
const PROFILE = { id: 'user-1', first_name: 'Priya', last_name: 'S', username: 'Priya_S', created_at: '2026-12-01' }
const USAGE = {
  can_start: true,
  message: null,
  reason: null,
  reports_left_today: 1,
  reports_left_this_month: 7,
  reports_per_day: 2,
  reports_per_month: 10,
  is_guest: false,
}

function openAccount(setup: FakeSetup = {}) {
  const fake = fakeSupabase({ user: PRIYA, profile: PROFILE, ...setup })
  const auth: Auth = { ...authWith(fake.client, 'account'), getToken: async () => 'priya-token' }
  server.use(
    http.get('*/api/me/usage', () => HttpResponse.json(USAGE)),
    http.get('*/api/usernames/:name', ({ params }) =>
      HttpResponse.json({
        username: params.name,
        available: params.name !== 'taken_name',
        reason: params.name === 'taken_name' ? 'That username is taken. Try another.' : null,
      }),
    ),
  )
  const page = renderAt('/account', auth)
  return { ...fake, ...page, user: userEvent.setup() }
}

const card = (name: string) => screen.getByRole('region', { name })

afterEach(() => vi.restoreAllMocks())

describe('who can see the account page', () => {
  it('sends a visitor to sign in first, then back here', () => {
    const fake = fakeSupabase()
    const { router } = renderAt('/account', authWith(fake.client, 'none'))
    expect(router.state.location.pathname).toBe('/signin')
    expect(router.state.location.search).toBe('?next=%2Faccount')
  })

  it('asks a guest to create an account', () => {
    const fake = fakeSupabase({ user: { id: 'anon', is_anonymous: true } })
    renderAt('/account', authWith(fake.client, 'guest'))
    expect(screen.getByRole('link', { name: 'Create an account' })).toHaveAttribute('href', '/signin?mode=signup')
  })

  it('says accounts are off when the server runs without them', () => {
    renderAt('/account', OPEN_MODE)
    expect(screen.getByText("Accounts aren't turned on for this copy of Strata.")).toBeInTheDocument()
  })

  it('sends someone who never finished setting up back to the Sign in page', async () => {
    const fake = fakeSupabase({ user: PRIYA, profile: null })
    server.use(http.get('*/api/me/usage', () => HttpResponse.json(USAGE)))
    const { router } = renderAt('/account', authWith(fake.client, 'account'))
    await waitFor(() => expect(router.state.location.pathname).toBe('/signin'))
  })
})

describe('reports left and the profile', () => {
  it('shows what is left as "1 of 2" and "7 of 10", the profile and the email', async () => {
    openAccount()
    const usage = await screen.findByRole('region', { name: 'Reports left' })
    await waitFor(() => expect(usage).toHaveTextContent('1 of 2'))
    expect(usage).toHaveTextContent('7 of 10')
    expect(usage).toHaveTextContent('Resets at midnight UTC')
    const profile = card('Profile')
    expect(within(profile).getByText('Priya_S')).toBeInTheDocument()
    expect(profile).toHaveTextContent('Signed in with priya@example.com')
  })

  it('edits the names and username and saves them', async () => {
    const { user, updated } = openAccount()
    await user.click(await screen.findByRole('button', { name: 'Edit' }))
    const name = screen.getByLabelText('First name')
    await user.clear(name)
    await user.type(name, 'Priyanka')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => expect(updated).toEqual([{ first_name: 'Priyanka', last_name: 'S', username: 'Priya_S' }]))
    expect(await screen.findByRole('status')).toHaveTextContent('Profile saved')
    expect(within(card('Profile')).getByText('Priyanka')).toBeInTheDocument()
  })

  it("won't save a username someone else has", async () => {
    const { user, updated } = openAccount()
    await user.click(await screen.findByRole('button', { name: 'Edit' }))
    const username = screen.getByLabelText('Username')
    await user.clear(username)
    await user.type(username, 'taken_name')
    // Said as soon as the check answers, before anything is saved
    await waitFor(() => expect(username).toHaveAccessibleDescription('That username is taken. Try another.'), {
      timeout: 2000,
    })
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    expect(updated).toEqual([])
  })
})

describe('sign-in and security', () => {
  it('sends a confirmation link to a new email, and refuses the current one', async () => {
    const { user, auth } = openAccount()
    await user.click(await screen.findByRole('button', { name: 'Change email' }))
    await user.type(screen.getByLabelText('New email'), 'PRIYA@example.com')
    await user.click(screen.getByRole('button', { name: 'Send confirmation link' }))
    expect(screen.getByLabelText('New email')).toHaveAccessibleDescription('That is already your email.')
    expect(auth.updateUser).not.toHaveBeenCalled()

    await user.clear(screen.getByLabelText('New email'))
    await user.type(screen.getByLabelText('New email'), 'priya.s@example.org')
    await user.click(screen.getByRole('button', { name: 'Send confirmation link' }))
    await waitFor(() =>
      expect(auth.updateUser).toHaveBeenCalledWith(
        { email: 'priya.s@example.org' },
        { emailRedirectTo: 'http://localhost:3000/account' },
      ),
    )
    expect(await screen.findByText(/We sent a confirmation link to priya.s@example.org/)).toBeInTheDocument()
  })

  it('changes the password only once it meets every rule', async () => {
    const { user, auth } = openAccount()
    await user.click(await screen.findByRole('button', { name: 'Change password' }))
    await user.type(screen.getByLabelText('New password'), 'priya1234')
    await user.type(screen.getByLabelText('Confirm new password'), 'priya1234')
    await user.click(screen.getByRole('button', { name: 'Save password' }))
    expect(auth.updateUser).not.toHaveBeenCalled()

    for (const label of ['New password', 'Confirm new password']) {
      await user.clear(screen.getByLabelText(label))
      await user.type(screen.getByLabelText(label), 'Rainfall42mm')
    }
    await user.click(screen.getByRole('button', { name: 'Save password' }))
    await waitFor(() => expect(auth.updateUser).toHaveBeenCalledWith({ password: 'Rainfall42mm' }))
    expect(await screen.findByRole('status')).toHaveTextContent('Password changed')
  })

  it('offers to add a password to an account that signs in with Google only', async () => {
    openAccount({ identities: [{ provider: 'google', identity_data: { email: 'priya@gmail.com' } }] })
    expect(await screen.findByRole('button', { name: 'Add a password' })).toBeInTheDocument()
    const google = (await screen.findByText('Linked: priya@gmail.com')).closest('li') as HTMLElement
    // The only way in can't be removed
    expect(within(google).getByRole('button', { name: 'Remove' })).toBeDisabled()
  })

  it('links GitHub, coming back to this page', async () => {
    const { user, auth } = openAccount()
    await user.click(await screen.findByRole('button', { name: 'Link GitHub' }))
    expect(auth.linkIdentity).toHaveBeenCalledWith({
      provider: 'github',
      options: { redirectTo: 'http://localhost:3000/account' },
    })
  })

  it('removes Google when there is another way to sign in', async () => {
    const { user } = openAccount({
      identities: [{ provider: 'email' }, { provider: 'google', identity_data: { email: 'priya@gmail.com' } }],
    })
    const google = (await screen.findByText('Linked: priya@gmail.com')).closest('li') as HTMLElement
    await user.click(within(google).getByRole('button', { name: 'Remove' }))
    expect(await screen.findByRole('status')).toHaveTextContent('Google sign-in removed')
    expect(await within(card('Sign-in and security')).findAllByText('Not linked')).toHaveLength(2)
  })

  it('signs out on every device and goes to the home page', async () => {
    const { user, auth, router } = openAccount()
    await user.click(await screen.findByRole('button', { name: 'Sign out everywhere' }))
    expect(auth.signOut).toHaveBeenCalledWith({ scope: 'global' })
    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
  })
})

describe('two-step sign-in', () => {
  it('turns on with the QR code, the typed key and a 6-digit code, then off again', async () => {
    const { user, auth } = openAccount()
    const twoStep = await screen.findByRole('region', { name: 'Two-step sign-in' })
    await user.click(await within(twoStep).findByRole('button', { name: 'Turn on' }))
    expect(within(twoStep).getByRole('img', { name: 'QR code for your authenticator app' })).toBeInTheDocument()
    expect(within(twoStep).getByText('JBSW Y3DP EHPK 3PXP')).toBeInTheDocument()

    await user.type(within(twoStep).getByLabelText('Enter the 6-digit code the app shows'), '12a3')
    await user.click(within(twoStep).getByRole('button', { name: 'Verify and turn on' }))
    expect(within(twoStep).getByRole('alert')).toHaveTextContent('Enter the 6 digits the app shows.')

    await user.type(within(twoStep).getByLabelText('Enter the 6-digit code the app shows'), '456')
    await user.click(within(twoStep).getByRole('button', { name: 'Verify and turn on' }))
    await waitFor(() =>
      expect(auth.mfa.challengeAndVerify).toHaveBeenCalledWith({ factorId: 'factor-new', code: '123456' }),
    )
    expect(await screen.findByRole('status')).toHaveTextContent('Two-step sign-in is on')
    expect(within(twoStep).getByText('On', { selector: 'span' })).toBeInTheDocument()

    await user.click(within(twoStep).getByRole('button', { name: 'Turn off' }))
    expect(await within(twoStep).findByRole('button', { name: 'Turn on' })).toBeInTheDocument()
    expect(auth.mfa.unenroll).toHaveBeenLastCalledWith({ factorId: 'factor-new' })
  })

  it('removes a half-set-up key when setup is cancelled', async () => {
    const { user, auth } = openAccount()
    const twoStep = await screen.findByRole('region', { name: 'Two-step sign-in' })
    await user.click(await within(twoStep).findByRole('button', { name: 'Turn on' }))
    await user.click(within(twoStep).getByRole('button', { name: 'Cancel' }))
    expect(auth.mfa.unenroll).toHaveBeenCalledWith({ factorId: 'factor-new' })
    expect(await within(twoStep).findByRole('button', { name: 'Turn on' })).toBeInTheDocument()
  })

  it('shows it as on for an account that already has it', async () => {
    openAccount({ twoStep: true })
    const twoStep = await screen.findByRole('region', { name: 'Two-step sign-in' })
    expect(await within(twoStep).findByRole('button', { name: 'Turn off' })).toBeInTheDocument()
  })
})

describe('download and delete', () => {
  it('downloads your data as the file the server names', async () => {
    let asked = ''
    server.use(
      http.get('*/api/me/export', ({ request }) => {
        asked = request.headers.get('Authorization') ?? ''
        return HttpResponse.json(
          { account: { username: 'Priya_S' }, reports: [] },
          { headers: { 'Content-Disposition': 'attachment; filename="strata-data-2026-12-02.json"' } },
        )
      }),
    )
    const saved: string[] = []
    URL.createObjectURL = vi.fn(() => 'blob:strata')
    URL.revokeObjectURL = vi.fn()
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      saved.push(this.download)
    })
    const { user } = openAccount()
    await user.click(await screen.findByRole('button', { name: 'Download' }))
    await waitFor(() => expect(saved).toEqual(['strata-data-2026-12-02.json']))
    expect(asked).toBe('Bearer priya-token')
  })

  it('unlocks Delete only once the username is typed, then deletes, signs out and goes home', async () => {
    let body: unknown = null
    server.use(
      http.delete('*/api/me', async ({ request }) => {
        body = await request.json()
        return new HttpResponse(null, { status: 204 })
      }),
    )
    const { user, auth, router } = openAccount()
    const remove = await screen.findByRole('button', { name: 'Delete my account' })
    expect(remove).toBeDisabled()
    await user.type(screen.getByLabelText('Type your username, Priya_S, to confirm'), 'priya_s')
    expect(remove).toBeEnabled()
    await user.click(remove)
    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
    expect(body).toEqual({ confirm: 'priya_s' })
    expect(auth.signOut).toHaveBeenCalledWith({ scope: 'local' })
  })

  it("says why an account can't be deleted yet", async () => {
    server.use(
      http.delete('*/api/me', () =>
        HttpResponse.json(
          { detail: 'A report is still running. Wait for it to finish, then try again.' },
          { status: 409 },
        ),
      ),
    )
    const { user, router } = openAccount()
    await user.type(await screen.findByLabelText('Type your username, Priya_S, to confirm'), 'Priya_S')
    await user.click(screen.getByRole('button', { name: 'Delete my account' }))
    expect(await screen.findByText(/A report is still running/)).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/account')
  })
})
