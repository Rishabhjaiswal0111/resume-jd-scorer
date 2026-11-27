import { createBrowserRouter } from 'react-router'

import { HomeRedirect, RequireAuth } from '@/features/auth/RequireAuth'
import { AnalyticsCandidatePage } from '@/pages/AnalyticsCandidatePage'
import { AnalyticsPage } from '@/pages/AnalyticsPage'
import { BoardPage } from '@/pages/BoardPage'
import { CandidatePage } from '@/pages/CandidatePage'
import { CompaniesPage } from '@/pages/CompaniesPage'
import { CompanyPage } from '@/pages/CompanyPage'
import { JobPage } from '@/pages/JobPage'
import { JobsPage } from '@/pages/JobsPage'
import { LoginPage } from '@/pages/LoginPage'
import { MyJobPage } from '@/pages/MyJobPage'
import { MyJobsPage } from '@/pages/MyJobsPage'
import { NewCompanyPage } from '@/pages/NewCompanyPage'
import { NewJobPage } from '@/pages/NewJobPage'
import { NewOpeningPage } from '@/pages/NewOpeningPage'
import { NotFoundPage } from '@/pages/NotFoundPage'
import { OpeningPage } from '@/pages/OpeningPage'
import { OpeningsPage } from '@/pages/OpeningsPage'
import { PortalPage } from '@/pages/PortalPage'
import { SearchPage } from '@/pages/SearchPage'
import { SignupPage } from '@/pages/SignupPage'

import { Layout } from './Layout'

export const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  // Candidates make their own account; team accounts are made by an admin (make).
  { path: '/signup', element: <SignupPage /> },
  { path: '/', element: <HomeRedirect /> },
  // The candidate's prep page: public, opened from the recruiter's link (no sign-in).
  { path: '/prep/:token', element: <PortalPage /> },
  // The candidates' jobs page: published openings, public, opened from the shared link.
  { path: '/board/:token', element: <BoardPage /> },
  {
    element: (
      <RequireAuth area="staff">
        <Layout area="staff" />
      </RequireAuth>
    ),
    children: [
      { path: '/jobs', element: <JobsPage /> },
      { path: '/jobs/new', element: <NewJobPage /> },
      { path: '/jobs/:jobId', element: <JobPage /> },
      { path: '/jobs/:jobId/candidates/:jobCandidateId', element: <CandidatePage /> },
      { path: '/openings', element: <OpeningsPage /> },
      { path: '/openings/new', element: <NewOpeningPage /> },
      { path: '/openings/companies', element: <CompaniesPage /> },
      { path: '/openings/companies/new', element: <NewCompanyPage /> },
      { path: '/openings/companies/:companyKey', element: <CompanyPage /> },
      { path: '/openings/:openingId', element: <OpeningPage /> },
      { path: '/search', element: <SearchPage /> },
      { path: '/analytics', element: <AnalyticsPage /> },
      { path: '/analytics/candidates/:userId', element: <AnalyticsCandidatePage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
  {
    // A candidate's own account: published jobs, their match, the job's prep.
    element: (
      <RequireAuth area="candidate">
        <Layout area="candidate" />
      </RequireAuth>
    ),
    children: [
      { path: '/my/jobs', element: <MyJobsPage /> },
      { path: '/my/jobs/:openingId', element: <MyJobPage /> },
    ],
  },
])
