import { createBrowserRouter } from 'react-router'

import { PageShell } from '@/components/layout/PageShell'
import { AccountPage } from '@/pages/AccountPage'
import { AnalyzePage } from '@/pages/AnalyzePage'
import { HomePage } from '@/pages/HomePage'
import { LegalPage } from '@/pages/LegalPage'
import { MyReportsPage } from '@/pages/MyReportsPage'
import { NotFoundPage } from '@/pages/NotFoundPage'
import { Placeholder } from '@/pages/Placeholder'
import { ReportPage } from '@/pages/ReportPage'
import { SignInPage } from '@/pages/SignInPage'

// Every address on the site. The charting library loads only when a chart is drawn, so other pages stay light.
export const routes = [
  {
    element: <PageShell />,
    children: [
      { path: '/', element: <HomePage /> },
      { path: '/analyze', element: <AnalyzePage /> },
      { path: '/reports', element: <MyReportsPage /> },
      { path: '/reports/:reportId', element: <ReportPage /> },
      { path: '/samples/:slug', element: <Placeholder title="Sample report" /> },
      { path: '/account', element: <AccountPage /> },
      { path: '/signin', element: <SignInPage /> },
      { path: '/legal', element: <LegalPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]

export const router = createBrowserRouter(routes)
