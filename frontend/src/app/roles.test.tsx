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

/** An account in an institute (its students see the jobs their institute publishes). */
const user = (role: string) => ({
  body: {
    id: 'u1',
    email: 'x@y.io',
    name: 'Asha Kumar',
    is_demo: false,
    role,
    email_verified: true,
    organization: 'Test Institute',
  },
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
  it('sends a candidate from team pages to their jobs, with only Jobs and Plan', async () => {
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
    expect(screen.getByRole('link', { name: 'Plan' })).toBeInTheDocument()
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
      '/programs/institute': { body: { found: true, name: 'Test Institute' } },
      '/programs': { body: [{ id: 'p1', name: 'MBA 2027 · Marketing' }] },
    })
    const memory = renderAt('/login')
    fireEvent.click(await screen.findByRole('link', { name: 'Create a candidate account' }))
    fireEvent.change(await screen.findByLabelText('Full name'), {
      target: { value: 'Asha Kumar' },
    })
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'asha@x.io' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'secret-123' } })
    // The institute's code shows its name and then its programmes.
    fireEvent.change(screen.getByLabelText(/Institute code/), { target: { value: 'abcd2345' } })
    expect(await screen.findByText('Joining Test Institute')).toBeInTheDocument()
    // From the institute's list (required while it has any).
    fireEvent.change(await screen.findByLabelText('Programme'), { target: { value: 'p1' } })
    fireEvent.click(screen.getByRole('button', { name: /Create account/ }))
    await waitFor(() => expect(memory.state.location.pathname).toBe('/my/jobs'))
    const call = fetch.mock.calls.find(([u]) => String(u).endsWith('/auth/signup'))!
    expect(JSON.parse(String((call[1] as RequestInit).body))).toEqual({
      name: 'Asha Kumar',
      email: 'asha@x.io',
      password: 'secret-123',
      program_id: 'p1',
      invite_code: 'abcd2345',
      college: null,
      referral_code: null,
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
        origins: [],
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
  ])('%s sees Sync latest data: %s', async (role, shown) => {
    stubApi({ '/auth/me': user(role), '/health': HEALTH, '/openings': openings })
    renderAt('/openings')
    expect(await screen.findByTitle('No openings gathered yet')).toBeInTheDocument()
    expect(Boolean(screen.queryByRole('button', { name: 'Sync latest data' }))).toBe(shown)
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
    expect(screen.getByText('Check my match')).toBeInTheDocument()
    // One line: the default resume and programme; the rest behind Manage.
    expect(await screen.findByText('asha.pdf')).toBeInTheDocument()
    expect(screen.getByText(/· MBA 2027 · Marketing/)).toBeInTheDocument()
    expect(screen.queryByText('Default')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Manage' }))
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
    const picker = await screen.findByLabelText('Resume')
    expect(picker).toHaveValue('r1')
    fireEvent.change(picker, { target: { value: 'r2' } })
    fireEvent.click(screen.getByRole('button', { name: /Check my match/ }))
    expect(await screen.findByText('Strong sales internships.')).toBeInTheDocument()
    expect(screen.getByText('Two sales internships')).toBeInTheDocument()
    expect(screen.getByText('No FMCG experience')).toBeInTheDocument()
    // Every requirement: one click away.
    expect(screen.queryByText(/You meet this · PGDM 2027/)).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Requirements: 1 of 2 met/ }))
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
    expect(await screen.findByText('No prep for this job yet')).toBeInTheDocument()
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
      { kind: 'approve_prep', tone: 'urgent', title: 'Approve prep',
        detail: "2 candidates can't see any prep until it's approved.", count: 2, job_id: 'j1',
        job_title: 'Brand Manager', mine: true, owner: 'Rita', people: ['Asha Kumar', 'Leah Kaur'] },
      { kind: 'nudge_prep', tone: 'attention', title: "1 good match hasn't opened prep",
        detail: 'Worth a reminder.', count: 1, job_id: 'j2', job_title: 'Analyst', mine: false,
        owner: 'Ada', people: ['Noah Sutherland'] },
    ],
    jobs: [],
    candidates: [
      { user_id: 'u1', name: 'Asha Kumar', email: 'asha@x.io', program_id: 'p1',
        program: 'MBA 2027 · Marketing', signed_up_at: MATCH.checked_at, resumes: 1, applications: 1, scored: 1, best_score: '62',
        best_verdict: 'Possible fit', best_job: 'Brand Manager', visits: 2, active_seconds: 300,
        videos: 2, articles: 1, last_active_at: MATCH.checked_at },
      { user_id: 'u2', name: 'Noah Sutherland', email: 'noah@x.io', program_id: 'p2',
        program: 'MBA 2027 · Finance', signed_up_at: MATCH.checked_at, resumes: 1, applications: 1, scored: 1, best_score: '94',
        best_verdict: 'Strong fit', best_job: 'Analyst', visits: 0, active_seconds: 0, videos: 0,
        articles: 0, last_active_at: null },
    ],
    programs: [
      { program_id: 'p2', name: 'MBA 2027 · Finance', students: 1, applications: 1, scored: 1,
        avg_score: '94', good_fits: 1, opened: 0, engaged: 0, active_seconds: 0 },
      { program_id: 'p1', name: 'MBA 2027 · Marketing', students: 1, applications: 1, scored: 1,
        avg_score: '62', good_fits: 1, opened: 1, engaged: 1, active_seconds: 300 },
    ],
  } // prettier-ignore

  it('puts actions first, links the owner to act, and filters candidates', async () => {
    stubApi({ '/auth/me': user('recruiter'), '/health': HEALTH, '/analytics': { body: ANALYTICS } })
    renderAt('/analytics')
    expect(await screen.findByText('Approve prep')).toBeInTheDocument()
    expect(screen.getByText('· Brand Manager')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Approve/ })).toHaveAttribute(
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
    fireEvent.change(screen.getByLabelText('Programme'), { target: { value: 'p1' } })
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
    expect(screen.getAllByRole('link', { name: /^Open$/ })[0]).toHaveAttribute(
      'href',
      '/jobs/j1/candidates/jc1',
    )
  })

  it('compares programmes and opens one programme’s students', async () => {
    stubApi({ '/auth/me': user('recruiter'), '/health': HEALTH, '/analytics': { body: ANALYTICS } })
    const memory = renderAt('/analytics')
    fireEvent.click(await screen.findByRole('tab', { name: /Programmes/ }))
    const marketing = screen.getByRole('button', { name: /MBA 2027 · Marketing/ })
    expect(marketing).toHaveTextContent('Prep: 1 of 1 opened')
    fireEvent.click(marketing)
    // Drill down: the candidates of that programme (kept in the URL).
    await waitFor(() => expect(memory.state.location.search).toBe('?program=p1'))
    expect(screen.getAllByRole('link', { name: /@x.io/ })).toHaveLength(1)
    expect(screen.getByRole('link', { name: /Asha Kumar/ })).toBeInTheDocument()
  })

  it('shows one job by programme, and a programme narrows its applicants', async () => {
    const applicant = (id: string, name: string, program: string | null, score: string,
      visits: number) => ({
      job_candidate_id: `jc-${id}`, user_id: id, name, email: `${id}@x.io`,
      program_id: program, program: program ? `MBA 2027 · ${program}` : null, status: 'scored',
      score, verdict: 'Possible fit',
      engagement: { invited: true, opened_at: visits ? MATCH.checked_at : null,
        last_active_at: visits ? MATCH.checked_at : null, visits, active_seconds: visits * 60,
        videos_watched: visits, video_seconds: 0, articles_opened: 0 },
    }) // prettier-ignore
    const row = (id: string | null, name: string, applications: number, opened: number) => ({
      program_id: id, name, students: applications, applications, scored: applications,
      avg_score: '60', good_fits: applications, opened, engaged: opened, active_seconds: 60 * opened,
    }) // prettier-ignore
    stubApi({
      '/auth/me': user('recruiter'),
      '/health': HEALTH,
      '/analytics/jobs/j1': {
        body: {
          job: { job_id: 'j1', title: 'Brand Manager', company: 'Ironleaf', owner: 'Rita',
            mine: true, candidates: 3, applied: 3, scored: 3, avg_score: '60', best_score: '70',
            good_fits: 3, prep_state: 'shared', opened: 2, engaged: 2, open_reports: 0 },
          programs: [row('Marketing', 'MBA 2027 · Marketing', 2, 2),
            row(null, 'No programme', 1, 0)],
          applicants: [applicant('u1', 'Asha Kumar', 'Marketing', '70', 2),
            applicant('u2', 'Leah Kaur', 'Marketing', '60', 1),
            applicant('u3', 'Chen Test', null, '50', 0)],
        },
      },
    }) // prettier-ignore
    renderAt('/analytics/jobs/j1')
    expect(await screen.findByRole('heading', { name: 'Brand Manager' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Open job/ })).toHaveAttribute('href', '/jobs/j1')
    expect(screen.getByText('2 of 3')).toBeInTheDocument() // opened prep, students only
    expect(screen.getAllByRole('link', { name: /@x.io/ })).toHaveLength(3)
    fireEvent.click(screen.getByRole('button', { name: /No programme/ }))
    const left = screen.getAllByRole('link', { name: /@x.io/ })
    expect(left).toHaveLength(1)
    expect(left[0]).toHaveTextContent('Chen Test')
    expect(left[0]).toHaveTextContent('Prep not opened')
    fireEvent.click(screen.getByRole('button', { name: 'Show everyone' }))
    expect(screen.getAllByRole('link', { name: /@x.io/ })).toHaveLength(3)
  })

  it('keeps the programme list: add one; one with students can’t be removed', async () => {
    const fetch = stubApi({
      '/auth/me': user('recruiter'),
      '/health': HEALTH,
      '/analytics': { body: ANALYTICS },
      '/programs': {
        body: [
          { id: 'p1', name: 'MBA 2027 · Marketing' },
          { id: 'p3', name: 'PGDM 2027' },
        ],
      },
      'POST /programs': { status: 201, body: { id: 'p4', name: 'MBA 2027 · HR' } },
    })
    renderAt('/programs')
    expect(await screen.findByText('MBA 2027 · Marketing')).toBeInTheDocument()
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Remove MBA 2027 · Marketing' })).toBeDisabled(),
    )
    expect(screen.getByRole('button', { name: 'Remove PGDM 2027' })).toBeEnabled()
    fireEvent.change(screen.getByLabelText('New programme'), { target: { value: 'MBA 2027 · HR' } })
    fireEvent.click(screen.getByRole('button', { name: /Add/ }))
    await waitFor(() =>
      expect(
        fetch.mock.calls.some(
          ([u, i]) => String(u).endsWith('/programs') && (i as RequestInit)?.method === 'POST',
        ),
      ).toBe(true),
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
