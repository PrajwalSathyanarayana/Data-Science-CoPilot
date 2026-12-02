# Strata website

The React frontend for Strata. It talks only to the Strata API (`/api/...`) and to Supabase for sign-in.

## Run it

```bash
npm install
npm run dev        # http://localhost:5173 (the API is expected on http://localhost:5000)
```

For an API on another address, set `STRATA_API_URL` before starting, e.g. `STRATA_API_URL=http://localhost:5001`.

## Sign-in (optional in development)

Without settings the site runs in open mode, like the API in development: no sign-in, no limits. To use the real
Supabase project, create `frontend/.env.local` (never committed) with:

```
VITE_SUPABASE_URL=https://<project-id>.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=<the publishable key>
```

Only the publishable key goes here: it is meant to be public. The secret key stays on the server.

Once Supabase's CAPTCHA protection is on, also add the Cloudflare Turnstile **site key** (public, like the
publishable key; the secret key goes only in Supabase's dashboard):

```
VITE_TURNSTILE_SITE_KEY=<your Turnstile site key>
```

Without it the sign-in forms show no bot check and send no token.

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
- `src/features/`: each page's parts (upload, home, analyze, auth, report)
- `src/api/`: calls to the Strata API; every answer is checked against a Zod schema before a page uses it
- `src/test/`: test setup, a stand-in API (MSW) so tests never reach anything real, and a stand-in for the charting
  library (jsdom can't draw)
- `src/test/fixtures/`: real finished reports, saved by `python -m scripts.make_frontend_fixtures`; only tests use them
- `src/components/`: shared pieces (top bar, footer, logo, light/dark switch)
- `src/lib/`: helpers
- `src/styles/index.css`: the colour tokens for light and dark; components use the token names, never raw colours
- `src/assets/brand/`: logo, mark and chatbot icon
