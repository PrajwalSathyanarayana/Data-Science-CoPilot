import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'

import { passwordChecks, passwordStrength } from '@/lib/passwordRules'
import { authWith, fakeSupabase } from '@/test/fakeSupabase'
import { renderAt } from '@/test/render'
import { server } from '@/test/server'

// The sign-in page, against a stand-in for Supabase: what is checked on the page, what is sent, and where
// people end up

function usernames(taken: string[] = []) {
  server.use(
    http.get('*/api/usernames/:name', ({ params }) => {
      const name = String(params.name)
      const isTaken = taken.includes(name.toLowerCase())
      return HttpResponse.json({
        username: name,
        available: !isTaken,
        reason: isTaken ? 'That username is taken. Try another.' : null,
      })
    }),
  )
}

async function fillSignUp(user: ReturnType<typeof userEvent.setup>, password = 'Rainfall42mm') {
  await user.type(screen.getByLabelText('First name'), 'Priya')
  await user.type(screen.getByLabelText('Last name'), 'Sharma')
  await user.type(screen.getByLabelText('Username'), 'priya_s')
  await user.type(screen.getByLabelText('Email'), 'priya@example.com')
  if (password) {
    await user.type(screen.getByLabelText('Password'), password)
    await user.type(screen.getByLabelText('Confirm password'), password)
  }
  await user.click(screen.getByRole('checkbox'))
}

describe('the password rule', () => {
  it('refuses easy guesses', () => {
    const failed = (pw: string, personal: string[] = []) =>
      passwordChecks(pw, personal)
        .filter((c) => !c.ok)
        .map((c) => c.key)
    expect(failed('Rainfall42mm')).toEqual([])
    expect(failed('short1')).toEqual(['length'])
    expect(failed('onlyletters')).toEqual(['mix'])
    expect(failed('password1')).toContain('common')
    expect(failed('my4321pass')).toEqual(['sequence']) // runs backwards count too
    expect(failed('zzzz7zebra')).toEqual(['repeat'])
    expect(failed('priya2026x', ['Priya'])).toEqual(['personal'])
  })

  it('rates strength from the rules met and the length', () => {
    const strength = (pw: string) => passwordStrength(pw, passwordChecks(pw, []))
    expect([strength(''), strength('abc'), strength('Rainfall42mm'), strength('Rainfall42')]).toEqual([0, 1, 4, 3])
  })
})

describe('signing in', () => {
  it('checks the form on the page and sends nothing until it is right', async () => {
    const fake = fakeSupabase()
    const user = userEvent.setup()
    renderAt('/signin', authWith(fake.client))
    await user.click(await screen.findByRole('button', { name: 'Sign in' }))
    expect(screen.getByRole('alert')).toHaveTextContent('Please fix 2 things below.')
    expect(screen.getByText('Enter your email address.')).toBeInTheDocument()
    expect(fake.auth.signInWithPassword).not.toHaveBeenCalled()
  })

  it('signs in and goes on to My reports', async () => {
    const fake = fakeSupabase({ profile: { id: 'user-1', username: 'priya_s' } })
    const user = userEvent.setup()
    const { router } = renderAt('/signin', authWith(fake.client))
    await user.type(await screen.findByLabelText('Email'), 'priya@example.com')
    await user.type(screen.getByLabelText('Password'), 'Rainfall42mm')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/reports'))
    expect(fake.auth.signInWithPassword).toHaveBeenCalledWith({
      email: 'priya@example.com',
      password: 'Rainfall42mm',
      options: { captchaToken: undefined },
    })
  })

  it('never sends anyone to another site after signing in', async () => {
    const fake = fakeSupabase({ user: { id: 'user-1' }, profile: { id: 'user-1' } })
    const { router } = renderAt('/signin?next=//evil.example/steal', authWith(fake.client, 'account'))
    await waitFor(() => expect(router.state.location.pathname).toBe('/reports'))
  })

  it('a wrong email or password gets one message that names neither', async () => {
    const fake = fakeSupabase({ signInError: { code: 'invalid_credentials', status: 400 } })
    const user = userEvent.setup()
    renderAt('/signin', authWith(fake.client))
    await user.type(await screen.findByLabelText('Email'), 'priya@example.com')
    await user.type(screen.getByLabelText('Password'), 'wrong-one-9')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent("That email and password don't match an account.")
  })

  it('asks for the 6-digit code when two-step sign-in is on', async () => {
    const fake = fakeSupabase({ twoStep: true, profile: { id: 'user-1' } })
    const user = userEvent.setup()
    const { router } = renderAt('/signin', authWith(fake.client))
    await user.type(await screen.findByLabelText('Email'), 'priya@example.com')
    await user.type(screen.getByLabelText('Password'), 'Rainfall42mm')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('heading', { name: 'Enter your sign-in code' })).toBeInTheDocument()
    await user.type(screen.getByLabelText('6-digit code'), '12a3456')
    expect(screen.getByLabelText('6-digit code')).toHaveValue('123456') // digits only
    await user.click(screen.getByRole('button', { name: 'Verify' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/reports'))
    expect(fake.auth.mfa.challengeAndVerify).toHaveBeenCalledWith({ factorId: 'factor-1', code: '123456' })
  })

  it("a sign-in link is always 'sent', so nobody can learn which emails have accounts", async () => {
    const fake = fakeSupabase({ otpError: { code: 'otp_disabled', status: 422 } })
    const user = userEvent.setup()
    renderAt('/signin', authWith(fake.client))
    await user.type(await screen.findByLabelText('Email'), 'nobody@example.com')
    await user.click(screen.getByRole('button', { name: 'Email me a sign-in link' }))
    expect(await screen.findByRole('heading', { name: 'Check your email' })).toBeInTheDocument()
    expect(screen.getByText(/If nobody@example.com has a Strata account/)).toBeInTheDocument()
  })
})

describe('creating an account', () => {
  it('checks every field and shows the password rules as you type', async () => {
    usernames(['priya_s'])
    const fake = fakeSupabase()
    const user = userEvent.setup()
    renderAt('/signin?mode=signup', authWith(fake.client))
    expect(await screen.findByRole('heading', { name: 'Create your Strata account' })).toBeInTheDocument()
    await user.type(screen.getByLabelText('Username'), 'Priya_S')
    expect(await screen.findByText('That username is taken. Try another.')).toBeInTheDocument()
    await user.type(screen.getByLabelText('Password'), 'password1')
    expect(screen.getByText('Not a commonly used password')).toHaveTextContent('(not met)')
    await user.click(screen.getByRole('button', { name: 'Create account' }))
    expect(screen.getAllByRole('alert')[0]).toHaveTextContent(/Please fix \d things below/)
    expect(fake.auth.signUp).not.toHaveBeenCalled()
  })

  it('sends the details with the sign-up and asks to confirm the email', async () => {
    usernames()
    const fake = fakeSupabase()
    const user = userEvent.setup()
    renderAt('/signin?mode=signup', authWith(fake.client))
    await screen.findByRole('heading', { name: 'Create your Strata account' })
    await fillSignUp(user)
    expect(await screen.findByText('Available')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Create account' }))
    expect(await screen.findByText(/We sent a confirmation link to priya@example.com/)).toBeInTheDocument()
    const sent = fake.auth.signUp.mock.calls[0]![0] as { options: { data: Record<string, unknown> } }
    expect(sent.options.data).toMatchObject({ first_name: 'Priya', last_name: 'Sharma', username: 'priya_s' })
    expect(sent.options.data.accepted_terms_at).toEqual(expect.any(String))
  })

  it('a guest keeps their session, and chooses a password after confirming the email', async () => {
    usernames()
    const fake = fakeSupabase({ user: { id: 'anon-1', is_anonymous: true } })
    const user = userEvent.setup()
    renderAt('/signin?mode=signup', authWith(fake.client, 'guest'))
    expect(await screen.findByText(/Your guest report moves to your new account/)).toBeInTheDocument()
    expect(screen.queryByLabelText('Password')).not.toBeInTheDocument()
    await fillSignUp(user, '')
    await user.click(screen.getByRole('button', { name: 'Create account' }))
    expect(await screen.findByRole('heading', { name: 'Check your email' })).toBeInTheDocument()
    expect(fake.auth.signUp).not.toHaveBeenCalled()
    expect(fake.auth.updateUser).toHaveBeenCalledWith(
      { email: 'priya@example.com', data: expect.objectContaining({ username: 'priya_s', needs_password: true }) },
      { emailRedirectTo: expect.stringContaining('/signin?finish=1') },
    )
  })

  it('a guest creating an account with Google links it to their own sign-in', async () => {
    guestServer()
    const fake = fakeSupabase({ user: { id: 'anon-1', is_anonymous: true } })
    const user = userEvent.setup()
    renderAt('/signin?mode=signup', authWith(fake.client, 'guest'))
    await user.click(await screen.findByRole('button', { name: /Google/ }))
    await waitFor(() => expect(fake.auth.linkIdentity).toHaveBeenCalled())
    expect(fake.auth.signInWithOAuth).not.toHaveBeenCalled()
  })
})

// ---------------------------------------------------------------------------
// A guest signs in to an account they already have: their report comes with them
// ---------------------------------------------------------------------------

const TICKET = { ticket: 'anon-1.1900000000.sig', expires_at: '2099-01-01T00:00:00+00:00' }
const KEPT = 'strata.guest-report-ticket'

function guestServer(moved = 1, claimStatus = 200) {
  const calls: { path: string; token: string | null; body?: unknown }[] = []
  server.use(
    http.post('*/api/me/guest-ticket', ({ request }) => {
      calls.push({ path: 'ticket', token: request.headers.get('Authorization') })
      return HttpResponse.json(TICKET)
    }),
    http.post('*/api/me/claim-guest-report', async ({ request }) => {
      calls.push({ path: 'claim', token: request.headers.get('Authorization'), body: await request.json() })
      return claimStatus === 200
        ? HttpResponse.json({ moved })
        : HttpResponse.json({ detail: 'not valid' }, { status: claimStatus })
    }),
  )
  return calls
}

describe("a guest's report follows them to their account", () => {
  it('says so on the Sign in tab', async () => {
    guestServer()
    const fake = fakeSupabase({ user: { id: 'anon-1', is_anonymous: true } })
    renderAt('/signin', authWith(fake.client, 'guest'))
    expect(
      await screen.findByText(
        "You're using Strata as a guest. Your guest report moves to your account when you sign in.",
      ),
    ).toBeInTheDocument()
  })

  it('with email and password: the ticket is asked for as the guest, and used as the account', async () => {
    const calls = guestServer()
    const fake = fakeSupabase({ user: { id: 'anon-1', is_anonymous: true }, profile: { id: 'user-1' } })
    const user = userEvent.setup()
    const { router } = renderAt('/signin', authWith(fake.client, 'guest'))
    await user.type(await screen.findByLabelText('Email'), 'priya@example.com')
    await user.type(screen.getByLabelText('Password'), 'Rainfall42mm')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/reports'))
    expect(calls[0]).toEqual({ path: 'ticket', token: 'Bearer token-anon-1' })
    expect(calls.at(-1)).toEqual({ path: 'claim', token: 'Bearer token-user-1', body: { ticket: TICKET.ticket } })
    expect(localStorage.getItem(KEPT)).toBeNull() // used once
  })

  it('with Google: signs in to the existing account (not linking it), with the ticket kept first', async () => {
    const calls = guestServer()
    const fake = fakeSupabase({ user: { id: 'anon-1', is_anonymous: true } })
    const user = userEvent.setup()
    renderAt('/signin', authWith(fake.client, 'guest'))
    await user.click(await screen.findByRole('button', { name: /Google/ }))
    await waitFor(() => expect(fake.auth.signInWithOAuth).toHaveBeenCalled())
    expect(fake.auth.linkIdentity).not.toHaveBeenCalled()
    expect(calls.map((c) => c.path)).toContain('ticket')
    expect(JSON.parse(localStorage.getItem(KEPT)!)).toEqual(TICKET)
  })

  it('coming back from Google as the account, the report moves', async () => {
    const calls = guestServer()
    localStorage.setItem(KEPT, JSON.stringify(TICKET))
    const fake = fakeSupabase({ user: { id: 'user-3', email: 'sam@example.com' }, profile: { id: 'user-3' } })
    const { router } = renderAt('/signin', authWith(fake.client, 'account'))
    await waitFor(() => expect(router.state.location.pathname).toBe('/reports'))
    expect(calls).toEqual([{ path: 'claim', token: 'Bearer token-user-3', body: { ticket: TICKET.ticket } }])
  })

  it('with two-step sign-in on, the report moves only after the code', async () => {
    const calls = guestServer()
    const fake = fakeSupabase({ user: { id: 'anon-1', is_anonymous: true }, twoStep: true, profile: { id: 'user-1' } })
    const user = userEvent.setup()
    const { router } = renderAt('/signin', authWith(fake.client, 'guest'))
    await user.type(await screen.findByLabelText('Email'), 'priya@example.com')
    await user.type(screen.getByLabelText('Password'), 'Rainfall42mm')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    await screen.findByRole('heading', { name: 'Enter your sign-in code' })
    expect(calls.some((c) => c.path === 'claim')).toBe(false)
    await user.type(screen.getByLabelText('6-digit code'), '123456')
    await user.click(screen.getByRole('button', { name: 'Verify' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/reports'))
    expect(calls.filter((c) => c.path === 'claim')).toHaveLength(1)
  })

  it('a ticket the server refuses is dropped, and the sign-in still finishes', async () => {
    guestServer(0, 400)
    localStorage.setItem(KEPT, JSON.stringify(TICKET))
    const fake = fakeSupabase({ user: { id: 'user-3' }, profile: { id: 'user-3' } })
    const { router } = renderAt('/signin', authWith(fake.client, 'account'))
    await waitFor(() => expect(router.state.location.pathname).toBe('/reports'))
    expect(localStorage.getItem(KEPT)).toBeNull()
  })

  it('an expired ticket is never sent', async () => {
    const calls = guestServer()
    localStorage.setItem(KEPT, JSON.stringify({ ...TICKET, expires_at: '2020-01-01T00:00:00Z' }))
    const fake = fakeSupabase({ user: { id: 'user-3' }, profile: { id: 'user-3' } })
    const { router } = renderAt('/signin', authWith(fake.client, 'account'))
    await waitFor(() => expect(router.state.location.pathname).toBe('/reports'))
    expect(calls).toEqual([])
  })
})

describe('coming back signed in', () => {
  it('after Google or GitHub: finish with a username, names filled in from the provider', async () => {
    usernames()
    const fake = fakeSupabase({
      user: { id: 'user-3', email: 'sam@example.com', user_metadata: { full_name: 'Sam Lee' } },
    })
    const user = userEvent.setup()
    const { router } = renderAt('/signin', authWith(fake.client, 'account'))
    expect(await screen.findByRole('heading', { name: 'Finish setting up your account' })).toBeInTheDocument()
    expect(screen.getByLabelText('First name')).toHaveValue('Sam')
    expect(screen.getByLabelText('Last name')).toHaveValue('Lee')
    await user.type(screen.getByLabelText('Username'), 'sam_lee')
    await user.click(screen.getByRole('checkbox'))
    await user.click(screen.getByRole('button', { name: 'Finish' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/reports'))
    expect(fake.inserted).toEqual([{ id: 'user-3', first_name: 'Sam', last_name: 'Lee', username: 'sam_lee' }])
  })

  it('after confirming the email, the sign-up details are saved without asking again', async () => {
    const fake = fakeSupabase({
      user: {
        id: 'user-4',
        email: 'priya@example.com',
        user_metadata: {
          first_name: 'Priya',
          last_name: 'Sharma',
          username: 'priya_s',
          accepted_terms_at: '2026-12-01',
        },
      },
    })
    const { router } = renderAt('/signin?finish=1', authWith(fake.client, 'account'))
    await waitFor(() => expect(router.state.location.pathname).toBe('/reports'))
    expect(fake.inserted).toEqual([{ id: 'user-4', first_name: 'Priya', last_name: 'Sharma', username: 'priya_s' }])
  })

  it('a username taken in the meantime is caught when saving', async () => {
    usernames()
    const fake = fakeSupabase({
      user: { id: 'user-5', email: 'a@example.com', user_metadata: {} },
      insertError: { code: '23505' },
    })
    const user = userEvent.setup()
    renderAt('/signin', authWith(fake.client, 'account'))
    await user.type(await screen.findByLabelText('First name'), 'Ana')
    await user.type(screen.getByLabelText('Last name'), 'Diaz')
    await user.type(screen.getByLabelText('Username'), 'ana_d')
    await user.click(screen.getByRole('checkbox'))
    await user.click(screen.getByRole('button', { name: 'Finish' }))
    expect(await screen.findByText('That username is taken. Try another.')).toBeInTheDocument()
  })

  it('a guest who confirmed their email chooses a password, and keeps their session', async () => {
    const fake = fakeSupabase({
      user: {
        id: 'anon-1',
        email: 'priya@example.com',
        user_metadata: {
          first_name: 'Priya',
          last_name: 'S',
          username: 'priya_s',
          accepted_terms_at: 'x',
          needs_password: true,
        },
      },
      profile: null,
    })
    const user = userEvent.setup()
    const { router } = renderAt('/signin?finish=1', authWith(fake.client, 'account'))
    const form = (await screen.findByRole('heading', { name: 'Finish setting up your account' })).closest('form')!
    await user.type(within(form).getByLabelText('Password'), 'Rainfall42mm')
    await user.type(within(form).getByLabelText('Confirm password'), 'Rainfall42mm')
    await user.click(within(form).getByRole('button', { name: 'Finish' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/reports'))
    expect(fake.auth.updateUser).toHaveBeenCalledWith({ password: 'Rainfall42mm', data: { needs_password: false } })
  })

  it('a reset link opens the new-password form', async () => {
    const fake = fakeSupabase({ user: { id: 'user-1' }, profile: { id: 'user-1' } })
    renderAt('/signin?reset=1', authWith(fake.client, 'account'))
    expect(await screen.findByRole('heading', { name: 'Choose a new password' })).toBeInTheDocument()
  })
})

it('open mode says there is no sign-in on this copy', async () => {
  renderAt('/signin')
  expect(await screen.findByRole('heading', { name: "Sign-in isn't set up here" })).toBeInTheDocument()
})
