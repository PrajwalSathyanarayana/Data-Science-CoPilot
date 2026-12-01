import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'

import { routes } from '@/app/router'
import { FixedAuthProvider } from '@/features/auth/AuthProvider'
import type { Auth } from '@/features/auth/context'

// Open mode by default: no accounts, no tokens, like the API in development
export const OPEN_MODE: Auth = { enabled: false, ready: true, viewer: 'none', getToken: async () => null }

// Renders the whole site at one address, as a visitor would see it
export function renderAt(path: string, auth: Auth = OPEN_MODE) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return {
    router,
    ...render(
      <QueryClientProvider client={client}>
        <FixedAuthProvider value={auth}>
          <RouterProvider router={router} />
        </FixedAuthProvider>
      </QueryClientProvider>,
    ),
  }
}
