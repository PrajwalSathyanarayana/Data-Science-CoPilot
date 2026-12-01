# Strata website

The React frontend for Strata. It talks only to the Strata API (`/api/...`) and to Supabase for sign-in.

## Run it

```bash
npm install
npm run dev        # http://localhost:5173 (the API is expected on http://localhost:8000)
```

## Sign-in (optional in development)

Without settings the site runs in open mode, like the API in development: no sign-in, no limits. To use the real
Supabase project, create `frontend/.env.local` (never committed) with:

```
VITE_SUPABASE_URL=https://<project-id>.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=<the publishable key>
```

Only the publishable key goes here: it is meant to be public. The secret key stays on the server.

## Checks

```bash
npm run lint          # oxlint
npm run format:check  # prettier
npm run typecheck     # TypeScript, strict
npm test              # Vitest + Testing Library
npm run build         # production build in dist/
```

GitHub Actions runs all of them on every push.

## Layout

- `src/app/`: entry point, routes, providers
- `src/pages/`: one file per page
- `src/features/`: each page's parts (upload, home, ...)
- `src/api/`: calls to the Strata API; every answer is checked against a Zod schema before a page uses it
- `src/test/`: test setup, and a stand-in API (MSW) so tests never reach anything real
- `src/components/`: shared pieces (top bar, footer, logo, light/dark switch)
- `src/lib/`: helpers
- `src/styles/index.css`: the colour tokens for light and dark; components use the token names, never raw colours
- `src/assets/brand/`: logo, mark and chatbot icon
