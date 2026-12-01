import { createBrowserRouter } from 'react-router'

import { PageShell } from '@/components/layout/PageShell'
import { AnalyzePage } from '@/pages/AnalyzePage'
import { HomePage } from '@/pages/HomePage'
import { NotFoundPage } from '@/pages/NotFoundPage'
import { Placeholder } from '@/pages/Placeholder'

// Every address on the site. The report page will be loaded only when opened, so the home page stays light.
export const routes = [
  {
    element: <PageShell />,
    children: [
      { path: '/', element: <HomePage /> },
      { path: '/analyze', element: <AnalyzePage /> },
      { path: '/reports', element: <Placeholder title="My reports" /> },
      { path: '/reports/:reportId', element: <Placeholder title="Report" /> },
      { path: '/samples/:slug', element: <Placeholder title="Sample report" /> },
      { path: '/account', element: <Placeholder title="Account" /> },
      { path: '/signin', element: <Placeholder title="Sign in" /> },
      { path: '/legal', element: <Placeholder title="Privacy and Terms" /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]

export const router = createBrowserRouter(routes)
