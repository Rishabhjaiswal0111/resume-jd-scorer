import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { AppProviders } from './providers'
import { router } from './router'

type Route = { status?: number; body: unknown }

/** fetch stub answering by "METHOD path" or path; anything unlisted is a 404. */
function stubApi(routes: Record<string, Route>) {
  const fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const path =
      String(input)
        .replace(/^\/api\/v1/, '')
        .split('?')[0] ?? ''
    const method = init?.method ?? 'GET'
    const hit = routes[`${method} ${path}`] ??
      routes[path] ?? { status: 404, body: { error: { code: 'NOT_FOUND', message: 'x' } } }
    return new Response(JSON.stringify(hit.body), { status: hit.status ?? 200 })
  })
  vi.stubGlobal('fetch', fetch)
  return fetch
}

function renderAt(path: string) {
  const memory = createMemoryRouter(router.routes, { initialEntries: [path] })
  render(
    <AppProviders>
      <RouterProvider router={memory} />
    </AppProviders>,
  )
  return memory
}

const user = (role: string) => ({
  body: { id: 'u1', email: 'x@y.io', name: 'Asha Kumar', is_demo: false, role },
})
const HEALTH = { body: { status: 'ok', version: '0.1.0', env: 'dev' } }

const OPENING = {
  id: 'o1',
  title: 'Management Trainee',
  company: 'Asian Paints',
  sector: 'FMCG',
  location: 'Mumbai',
  cities: ['Mumbai'],
  posted_at: '2026-11-25T08:00:00Z',
  url: 'https://careers.example.com/mt',
  role_family_label: 'Sales',
  seniority_label: 'Entry',
  mentions_mba: true,
  closes_at: null,
  closed: false,
  closed_reason: null,
}
const MATCH = {
  status: 'scored',
  score: '72',
  verdict: 'Possible fit',
  checked_at: '2026-11-25T09:00:00Z',
}

const RESUMES = {
  body: [
    {
      id: 'r1',
      filename: 'asha.pdf',
      uploaded_at: MATCH.checked_at,
      headline: null,
      is_default: true,
      jobs: 1,
    },
    {
      id: 'r2',
      filename: 'asha-brand.pdf',
      uploaded_at: MATCH.checked_at,
      headline: null,
      is_default: false,
      jobs: 0,
    },
  ],
}
const PROFILE = {
  body: { name: 'Asha Kumar', email: 'asha@x.io', program: 'MBA 2027 · Marketing' },
}

afterEach(() => vi.unstubAllGlobals())

describe('each account stays in its own area', () => {
  it('sends a candidate from team pages to their jobs, with only a Jobs nav item', async () => {
    stubApi({
      '/auth/me': user('candidate'),
      '/health': HEALTH,
      '/me/resumes': { body: [] },
      '/me/profile': PROFILE,
      '/me/jobs': { body: { jobs: [], has_resume: false } },
    })
    const memory = renderAt('/openings')
    expect(await screen.findByRole('heading', { name: 'Jobs for you' })).toBeInTheDocument()
    expect(memory.state.location.pathname).toBe('/my/jobs')
    expect(screen.queryByRole('link', { name: 'Openings' })).toBeNull()
    expect(screen.queryByRole('link', { name: 'Search' })).toBeNull()
    expect(screen.getByText('Candidate')).toBeInTheDocument()
    expect(await screen.findByText('No jobs shared yet')).toBeInTheDocument()
  })

  it('sends a recruiter from candidate pages to the team jobs page', async () => {
    stubApi({ '/auth/me': user('recruiter'), '/health': HEALTH, '/jobs': { body: [] } })
    const memory = renderAt('/my/jobs')
    await waitFor(() => expect(memory.state.location.pathname).toBe('/jobs'))
    expect(await screen.findByRole('link', { name: 'Openings' })).toBeInTheDocument()
  })

  it('offers candidates a sign-up from sign-in, and signs them up', async () => {
    const fetch = stubApi({
      '/auth/me': { status: 401, body: { error: { code: 'UNAUTHENTICATED', message: 'x' } } },
      'POST /auth/signup': { status: 201, ...user('candidate') },
      '/health': HEALTH,
      '/me/resumes': { body: [] },
      '/me/profile': PROFILE,
      '/me/jobs': { body: { jobs: [], has_resume: false } },
    })
    const memory = renderAt('/login')
    fireEvent.click(await screen.findByRole('link', { name: 'Create a candidate account' }))
    fireEvent.change(await screen.findByLabelText('Full name'), {
      target: { value: 'Asha Kumar' },
    })
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'asha@x.io' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'secret-123' } })
    fireEvent.change(screen.getByLabelText(/Degree \/ programme/), {
      target: { value: 'MBA 2027 · Marketing' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Create account/ }))
    await waitFor(() => expect(memory.state.location.pathname).toBe('/my/jobs'))
    const call = fetch.mock.calls.find(([u]) => String(u).endsWith('/auth/signup'))!
    expect(JSON.parse(String((call[1] as RequestInit).body))).toEqual({
      name: 'Asha Kumar',
      email: 'asha@x.io',
      password: 'secret-123',
      program: 'MBA 2027 · Marketing',
    })
  })
})

describe('admin-only openings gathering', () => {
  const openings = {
    body: {
      items: [],
      total: 0,
      facets: {
        tracks: [],
        families: [],
        sectors: [],
        companies: [],
        cities: [],
        seniorities: [],
        mba: 0,
      },
      max_age_days: 7,
      companies_enabled: 70,
      sync: null,
      board: { token: 't', title: 'Jobs', count: 0 },
    },
  }
  it.each([
    ['admin', true],
    ['recruiter', false],
  ])('%s sees Refresh: %s', async (role, shown) => {
    stubApi({ '/auth/me': user(role), '/health': HEALTH, '/openings': openings })
    renderAt('/openings')
    expect(await screen.findByText('No openings gathered yet.')).toBeInTheDocument()
    expect(Boolean(screen.queryByRole('button', { name: 'Refresh' }))).toBe(shown)
  })
})

describe('candidate jobs', () => {
  it('lists published jobs with the match where checked', async () => {
    stubApi({
      '/auth/me': user('candidate'),
      '/health': HEALTH,
      '/me/resumes': RESUMES,
      '/me/profile': PROFILE,
      '/me/jobs': {
        body: {
          jobs: [
            { ...OPENING, match: MATCH },
            { ...OPENING, id: 'o2', title: 'Brand Analyst', match: null },
          ],
          has_resume: true,
        },
      },
    })
    renderAt('/my/jobs')
    const link = await screen.findByRole('link', { name: 'Management Trainee' })
    expect(link).toHaveAttribute('href', '/my/jobs/o1')
    expect(screen.getByText('Possible fit')).toBeInTheDocument()
    expect(screen.getByText('Not checked')).toBeInTheDocument()
    expect(await screen.findByText('asha.pdf')).toBeInTheDocument()
    expect(screen.getByText('Default')).toBeInTheDocument()
    expect(screen.getByText(/asha@x.io · MBA 2027 · Marketing/)).toBeInTheDocument()
  })

  it('checks the match, shows the result in plain words, and opens prep', async () => {
    const detail = (extra: object) => ({
      body: { ...OPENING, description: 'Campus hiring.', prep_available: true, ...extra },
    })
    const fetch = stubApi({
      '/auth/me': user('candidate'),
      '/health': HEALTH,
      '/me/resumes': RESUMES,
      '/me/profile': PROFILE,
      'GET /me/jobs/o1': detail({ match: null, match_detail: null }),
      'POST /me/jobs/o1/match': {
        status: 202,
        ...detail({
          match: MATCH,
          match_detail: {
            ...MATCH,
            summary: 'Strong sales internships.',
            strengths: ['Two sales internships'],
            gaps: ['No FMCG experience'],
            requirements: [
              { name: 'MBA / PGDM', importance: 'high', outcome: 'met', found: 'PGDM 2027' },
              { name: 'Hindi', importance: 'normal', outcome: 'unclear', found: '' },
            ],
            resume_id: 'r1',
            resume_filename: 'asha.pdf',
            message: null,
          },
        }),
      },
      '/me/jobs/o1/prep': {
        body: {
          job_title: 'Management Trainee',
          company: 'Asian Paints',
          first_name: 'Asha',
          off: true,
          pack: {
            fetched_at: null,
            company: null,
            company_profile: null,
            company_updates: [],
            role_videos: [],
            topics: [],
          },
        },
      },
    })
    renderAt('/my/jobs/o1')
    fireEvent.click(await screen.findByRole('tab', { name: /Interview prep/ }))
    expect(screen.getByText('Check your match first')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('tab', { name: /Your match/ }))
    // A resume just for this job (the default is picked unless changed).
    const picker = await screen.findByLabelText('Resume for this job')
    expect(picker).toHaveValue('r1')
    fireEvent.change(picker, { target: { value: 'r2' } })
    fireEvent.click(screen.getByRole('button', { name: /Check my match/ }))
    expect(await screen.findByText('Strong sales internships.')).toBeInTheDocument()
    expect(screen.getByText('Two sales internships')).toBeInTheDocument()
    expect(screen.getByText('No FMCG experience')).toBeInTheDocument()
    expect(screen.getByText(/You meet this · PGDM 2027/)).toBeInTheDocument()
    expect(screen.getByText('Not clear')).toBeInTheDocument()
    expect(
      fetch.mock.calls.some(
        ([u, i]) =>
          String(u) === '/api/v1/me/jobs/o1/match' && (i as RequestInit)?.method === 'POST',
      ),
    ).toBe(true)
    // The team switched prep off: nothing shown, and nothing tracked.
    fireEvent.click(screen.getByRole('tab', { name: /Interview prep/ }))
    expect(await screen.findByText('No prep material for this job')).toBeInTheDocument()
    expect(fetch.mock.calls.some(([u]) => String(u).includes('/prep/events'))).toBe(false)
  })
})

describe('team analytics', () => {
  const ANALYTICS = {
    totals: {
      candidate_accounts: 3, with_resume: 2, applications: 3, scored: 3, good_fits: 2,
      strong_fits: 1, avg_score: '71', prep_opened: 2, engaged: 1, active_7d: 2,
    },
    actions: [
      { kind: 'approve_prep', tone: 'urgent', title: 'Approve interview prep for Brand Manager',
        detail: "2 candidates can't see any prep until it's approved.", count: 2, job_id: 'j1',
        job_title: 'Brand Manager', mine: true, owner: 'Rita', people: ['Asha Kumar', 'Leah Kaur'] },
      { kind: 'nudge_prep', tone: 'attention', title: "1 good match hasn't opened prep for Analyst",
        detail: 'Worth a reminder.', count: 1, job_id: 'j2', job_title: 'Analyst', mine: false,
        owner: 'Ada', people: ['Noah Sutherland'] },
    ],
    jobs: [],
    candidates: [
      { user_id: 'u1', name: 'Asha Kumar', email: 'asha@x.io', program: 'MBA 2027 · Marketing',
        signed_up_at: MATCH.checked_at, resumes: 1, applications: 1, scored: 1, best_score: '62',
        best_verdict: 'Possible fit', best_job: 'Brand Manager', visits: 2, active_seconds: 300,
        videos: 2, articles: 1, last_active_at: MATCH.checked_at },
      { user_id: 'u2', name: 'Noah Sutherland', email: 'noah@x.io', program: 'MBA 2027 · Finance',
        signed_up_at: MATCH.checked_at, resumes: 1, applications: 1, scored: 1, best_score: '94',
        best_verdict: 'Strong fit', best_job: 'Analyst', visits: 0, active_seconds: 0, videos: 0,
        articles: 0, last_active_at: null },
    ],
    programs: ['MBA 2027 · Finance', 'MBA 2027 · Marketing'],
  } // prettier-ignore

  it('puts actions first, links the owner to act, and filters candidates', async () => {
    stubApi({ '/auth/me': user('recruiter'), '/health': HEALTH, '/analytics': { body: ANALYTICS } })
    renderAt('/analytics')
    expect(await screen.findByText('Approve interview prep for Brand Manager')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Review & approve/ })).toHaveAttribute(
      'href',
      '/jobs/j1?tab=prep',
    )
    // Not mine: no button, whose job it is instead.
    expect(screen.getByText("Ada's job")).toBeInTheDocument()
    expect(screen.getByText('Asha Kumar, Leah Kaur')).toBeInTheDocument()
    // Best match first, then filtered by programme.
    const links = screen.getAllByRole('link', { name: /@x.io/ })
    expect(links[0]).toHaveTextContent('Noah Sutherland')
    expect(links[0]).toHaveAttribute('href', '/analytics/candidates/u2')
    fireEvent.change(screen.getByLabelText('Programme'), {
      target: { value: 'MBA 2027 · Marketing' },
    })
    expect(screen.getAllByRole('link', { name: /@x.io/ })).toHaveLength(1)
    expect(
      screen.getByText(/5m · 2 videos · 1 article|5 min · 2 videos · 1 article/),
    ).toBeInTheDocument()
  })

  it('shows one candidate across jobs, linking to the scorecard on your own job', async () => {
    stubApi({
      '/auth/me': user('recruiter'),
      '/health': HEALTH,
      '/analytics/candidates/u1': {
        body: {
          user_id: 'u1', name: 'Asha Kumar', email: 'asha@x.io', program: 'MBA 2027 · Marketing',
          signed_up_at: MATCH.checked_at, visits: 2, active_seconds: 300, videos: 2, articles: 1,
          last_active_at: MATCH.checked_at,
          resumes: [{ filename: 'asha.pdf', uploaded_at: MATCH.checked_at, is_default: true }],
          applications: [
            { job_candidate_id: 'jc1', job_id: 'j1', job_title: 'Brand Manager', company: 'Ironleaf',
              owner: 'Rita', mine: true, status: 'scored', score: '62', verdict: 'Possible fit',
              summary: 'Brand intern with FMCG capstone.', resume_filename: 'asha.pdf',
              checked_at: MATCH.checked_at, prep_state: 'shared',
              engagement: { invited: true, opened_at: MATCH.checked_at, last_active_at: MATCH.checked_at,
                visits: 2, active_seconds: 300, videos_watched: 2, video_seconds: 200, articles_opened: 1 } },
          ],
        },
      },
    }) // prettier-ignore
    renderAt('/analytics/candidates/u1')
    expect(await screen.findByRole('heading', { name: 'Asha Kumar' })).toBeInTheDocument()
    expect(screen.getByText(/asha@x.io · MBA 2027 · Marketing/)).toBeInTheDocument()
    expect(screen.getByText('Brand intern with FMCG capstone.')).toBeInTheDocument()
    expect(screen.getByText('Prep shared')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Scorecard & activity/ })).toHaveAttribute(
      'href',
      '/jobs/j1/candidates/jc1',
    )
  })

  it('is closed to candidates', async () => {
    stubApi({
      '/auth/me': user('candidate'),
      '/health': HEALTH,
      '/me/resumes': { body: [] },
      '/me/profile': PROFILE,
      '/me/jobs': { body: { jobs: [], has_resume: false } },
    })
    const memory = renderAt('/analytics')
    await waitFor(() => expect(memory.state.location.pathname).toBe('/my/jobs'))
  })
})
