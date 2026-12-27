import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { AppProviders } from './providers'
import { router } from './router'

/** Plans, limits and the admin console in the UI (docs/adr/0018). */

type Route = { status?: number; body: unknown }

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

afterEach(() => vi.unstubAllGlobals())

const HEALTH = { body: { status: 'ok', version: '0.1.0', env: 'dev' } }
const me = (extra: Record<string, unknown>) => ({
  body: {
    id: 'u1',
    email: 'x@y.io',
    name: 'Ravi Rao',
    is_demo: false,
    role: 'candidate',
    email_verified: true,
    organization: null,
    ...extra,
  },
})
const PLAN = {
  plan: 'Free',
  code: 'student_free',
  status: 'active',
  status_reason: null,
  trial_ends_at: null,
  period_end: '2027-01-11T00:00:00Z',
  institute: null,
  features: { own_jobs: true },
  limits: { job_added: 3 },
  meters: [
    { meter: 'job_added', used: 3, limit: 3, left: 0, resets_at: '2027-01-11T00:00:00Z' },
    { meter: 'open_search', used: 1, limit: 3, left: 2, resets_at: '2027-01-11T00:00:00Z' },
  ],
  email_verified: true,
  referral_code: 'AB12CD34',
}
const RESUMES = {
  body: [
    {
      id: 'r1',
      filename: 'ravi.pdf',
      uploaded_at: '2026-12-01T00:00:00Z',
      headline: null,
      is_default: true,
      jobs: 1,
    },
  ],
}
const PROFILE = { body: { name: 'Ravi Rao', email: 'x@y.io', program_id: null, program: null } }

describe('a student on their own plan', () => {
  it('sees their jobs with readiness, and the limit with an upgrade link', async () => {
    stubApi({
      '/auth/me': me({}),
      '/health': HEALTH,
      '/me/plan': { body: PLAN },
      '/me/resumes': RESUMES,
      '/me/profile': PROFILE,
      '/me/gaps': { body: { gaps: [], jobs_checked: 0, locked: 0 } },
      '/me/tracked': {
        body: {
          has_resume: true,
          jobs: [
            {
              job_id: 'j1',
              title: 'Graduate Analyst',
              company: 'Acme',
              opening_id: null,
              url: null,
              closes_at: null,
              source: 'pasted',
              job_status: 'ready',
              match: {
                status: 'scored',
                score: '74',
                verdict: 'Possible fit',
                checked_at: '2026-12-10T00:00:00Z',
              },
              tracker_status: 'applied',
              readiness: {
                level: 'almost',
                next_step: 'Open the prep for this company',
                matched: true,
                prep_opened: false,
                practised: 3,
                practice_total: 4,
              },
              added_at: '2026-12-10T00:00:00Z',
            },
          ],
        },
      },
    })
    renderAt('/my/jobs')
    expect(await screen.findByRole('heading', { name: 'Your jobs' })).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: 'Graduate Analyst' })).toHaveAttribute(
      'href',
      '/my/tracked/j1',
    )
    expect(screen.getByText('Almost')).toBeInTheDocument()
    expect(screen.getByText('Open the prep for this company')).toBeInTheDocument()
    expect(screen.getByText('Applied')).toBeInTheDocument()
    // 0 of 3 left: the line offers an upgrade.
    expect(await screen.findByText(/0 of 3 left · Free/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Upgrade' })).toHaveAttribute('href', '/my/plan')
    expect(screen.getByRole('link', { name: 'Plan' })).toBeInTheDocument()
  })

  it('says why adding a job was refused, in one line', async () => {
    stubApi({
      '/auth/me': me({}),
      '/health': HEALTH,
      '/me/plan': { body: PLAN },
      '/me/resumes': RESUMES,
      '/me/profile': PROFILE,
      '/me/feed': {
        body: {
          delayed_hours: 24,
          all_companies: false,
          followed: 2,
          total: 1,
          families: [],
          cities: [],
          seniorities: [],
          openings: [
            {
              id: 'o1',
              title: 'Management Trainee',
              company: 'Asian Paints',
              sector: 'FMCG',
              location: 'Mumbai',
              posted_at: '2026-12-09T00:00:00Z',
              url: 'https://x.example.com',
              role_family_label: 'Sales',
              seniority_label: 'Entry',
              mentions_mba: true,
              closes_at: null,
              closed: false,
              closed_reason: null,
              fit: 'some',
              missing_skills: [],
              added_job_id: null,
              from_open_search: false,
            },
          ],
        },
      },
      'POST /me/tracked': {
        status: 402,
        body: {
          error: {
            code: 'LIMIT_REACHED',
            message: "You've added this month's jobs",
            details: { meter: 'job_added', used: 3, limit: 3 },
          },
        },
      },
    })
    renderAt('/my/jobs?tab=find')
    expect(await screen.findByText('Some of your skills')).toBeInTheDocument()
    expect(screen.getByText(/2 companies · new jobs shown after 24 h/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('checkbox', { name: /Select Management Trainee/ }))
    fireEvent.click(screen.getByRole('button', { name: /Add 1/ }))
    expect(await screen.findByText(/You've added this month's jobs/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'See plans' })).toHaveAttribute('href', '/my/plan')
  })

  it('asks for the email code before anything else', async () => {
    stubApi({
      '/auth/me': me({ email_verified: false, dev_code: '123456' }),
      '/health': HEALTH,
      '/me/plan': { body: { ...PLAN, email_verified: false } },
      '/me/resumes': RESUMES,
      '/me/profile': PROFILE,
      '/me/gaps': { body: { gaps: [], jobs_checked: 0, locked: 0 } },
      '/me/tracked': { body: { jobs: [], has_resume: true } },
    })
    renderAt('/my/jobs')
    expect(await screen.findByText(/to start your free week/)).toBeInTheDocument()
    expect(screen.getByText('Dev code: 123456')).toBeInTheDocument()
  })
})

describe('the platform admin', () => {
  it('starts in the console and sees clients with their usage', async () => {
    stubApi({
      '/auth/me': { body: { ...me({ role: 'admin' }).body, name: 'Root' } },
      '/health': HEALTH,
      '/admin/clients': {
        body: {
          total: 1,
          rows: [
            {
              kind: 'institute',
              id: 'i1',
              name: 'Hill College',
              email: null,
              college: null,
              plan: 'Trial',
              plan_code: 'institute_trial',
              plan_version: 1,
              status: 'trial',
              trial_ends_at: '2027-01-10T00:00:00Z',
              trial_days_left: 29,
              seats_used: 12,
              seats: 50,
              main_meter: {
                meter: 'match_check',
                used: 40,
                limit: 500,
                left: 460,
                resets_at: null,
              },
              at_limit: [],
              last_active: '2026-12-11T00:00:00Z',
              created_at: '2026-12-11T00:00:00Z',
            },
          ],
        },
      },
    })
    const memory = renderAt('/')
    await waitFor(() => expect(memory.state.location.pathname).toBe('/admin'))
    fireEvent.click(await screen.findByRole('tab', { name: 'Clients' }))
    expect(await screen.findByRole('link', { name: 'Hill College' })).toHaveAttribute(
      'href',
      '/admin/clients/institute/i1',
    )
    expect(screen.getByText(/12 of 50 students/)).toBeInTheDocument()
    expect(screen.getByText('40 / 500')).toBeInTheDocument()
    expect(screen.getByText(/trial · 29d/)).toBeInTheDocument()
  })

  it('looks up any email and offers a trial to one with no account', async () => {
    const day = (d: string) => ({
      day: d,
      signups: 0,
      institute_students: 0,
      verified: 0,
      institutes: 0,
      trials_started: 0,
      trials_ended: 0,
      paid_started: 0,
      active: 0,
      jobs_added: 0,
      match_checks: 0,
      open_search: 0,
      rechecks: 0,
      model_calls: 0,
      model_errors: 0,
      model_cost_usd: 0,
      emails_sent: 0,
      emails_failed: 0,
    })
    const nobody = {
      email: 'nova@mail.com',
      account: null,
      target: 'offer',
      target_id: null,
      note: null,
      client: null,
      usage: [],
      cost: [],
      jobs: 0,
      emails: [],
      offers: [],
      history: [],
    }
    const offered = {
      ...nobody,
      offers: [
        {
          id: 'o1',
          days: 21,
          reason: 'Fair lead',
          by: 'x@y.io',
          created_at: '2026-12-11T00:00:00Z',
          expires_at: '2027-01-10T00:00:00Z',
          used_at: null,
          cancelled_at: null,
        },
      ],
    }
    const fetch = stubApi({
      '/auth/me': { body: { ...me({ role: 'admin' }).body, name: 'Root' } },
      '/health': HEALTH,
      '/admin/ops/daily': {
        body: {
          timezone: 'Asia/Kolkata',
          days: [{ ...day('2026-12-11'), signups: 4, active: 9 }, day('2026-12-10')],
          trials_ending: [],
          new_clients: [],
          unverified: [],
        },
      },
      '/admin/ops/person': { body: nobody },
      'POST /admin/ops/trial': { body: offered },
    })
    renderAt('/admin')
    expect(await screen.findByText('Days in Asia/Kolkata')).toBeInTheDocument()
    expect(screen.getByText('Sign-ups today').nextSibling).toHaveTextContent('4')

    fireEvent.change(screen.getByLabelText('Email'), { target: { value: ' Nova@Mail.com ' } })
    fireEvent.click(screen.getByRole('button', { name: 'Look up' }))
    expect(await screen.findByText('no account')).toBeInTheDocument()
    expect(screen.getByText(/the trial starts when they sign up/)).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Days'), { target: { value: '21' } })
    fireEvent.change(screen.getByLabelText('Why'), { target: { value: 'Fair lead' } })
    fireEvent.click(screen.getByRole('button', { name: 'Offer a trial' }))
    expect(await screen.findByText(/Offer: 21 days/)).toBeInTheDocument()
    // An open offer can be extended or stopped, not offered again.
    expect(screen.queryByRole('button', { name: 'Offer a trial' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Stop trial' })).toBeInTheDocument()
    const sent = fetch.mock.calls.find(
      ([url, init]) => String(url).endsWith('/admin/ops/trial') && init?.method === 'POST',
    )
    expect(JSON.parse(String(sent?.[1]?.body))).toEqual({
      email: 'nova@mail.com',
      action: 'start',
      reason: 'Fair lead',
      days: 21,
    })
  })

  it('offers no trial buttons to a student on a paid plan', async () => {
    stubApi({
      '/auth/me': { body: { ...me({ role: 'admin' }).body, name: 'Root' } },
      '/health': HEALTH,
      '/admin/ops/daily': {
        body: {
          timezone: 'Asia/Kolkata',
          days: [],
          trials_ending: [],
          new_clients: [],
          unverified: [],
        },
      },
      '/admin/ops/person': {
        body: {
          email: 'kavya@mail.com',
          account: {
            id: 'k1',
            name: 'Kavya Rao',
            email: 'kavya@mail.com',
            role: 'candidate',
            verified: true,
            college: 'Christ University',
            institute_id: null,
            institute: null,
            created_at: '2026-12-11T00:00:00Z',
            last_active: null,
          },
          target: 'student',
          target_id: 'k1',
          note: null,
          client: {
            kind: 'student',
            id: 'k1',
            name: 'Kavya Rao',
            email: 'kavya@mail.com',
            college: 'Christ University',
            plan: 'Standard',
            plan_code: 'student_standard',
            plan_version: 2,
            status: 'active',
            trial_ends_at: null,
            trial_days_left: null,
            seats_used: null,
            seats: null,
            main_meter: null,
            at_limit: [],
            last_active: null,
            created_at: '2026-12-11T00:00:00Z',
          },
          usage: [],
          cost: [],
          jobs: 2,
          emails: [],
          offers: [],
          history: [],
        },
      },
    })
    renderAt('/admin')
    fireEvent.change(await screen.findByLabelText('Email'), {
      target: { value: 'kavya@mail.com' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Look up' }))
    expect(await screen.findByText('On a paid plan')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /trial|Extend/ })).toBeNull()
    expect(screen.getByRole('link', { name: 'Kavya Rao' })).toHaveAttribute(
      'href',
      '/admin/clients/student/k1',
    )
  })

  it("shows the institute's per-student cap, which only our team can change", async () => {
    stubApi({
      '/auth/me': me({ role: 'org_admin', organization: 'Hill College' }),
      '/health': HEALTH,
      '/institute': {
        body: {
          name: 'Hill College',
          invite_code: 'JTUYDT7M',
          plan: {
            ...PLAN,
            plan: 'Trial',
            code: 'institute_trial',
            status: 'trial',
            trial_ends_at: '2026-12-19T00:00:00Z',
            institute: 'Hill College',
            meters: [{ meter: 'match_check', used: 4, limit: 600, left: 596, resets_at: null }],
          },
          seats_used: 3,
          seats: 50,
          staff_used: 1,
          staff_limit: 3,
          per_student_cap: 30,
          staff: [],
          students: [],
          warning: null,
        },
      },
    })
    renderAt('/institute')
    expect(await screen.findByText('Each student: up to 30 checks a month')).toBeInTheDocument()
    expect(screen.getByText('JTUYDT7M')).toBeInTheDocument()
    expect(screen.queryByLabelText(/Checks per student/)).toBeNull()
  })

  it('a recruiter has no Admin in the nav', async () => {
    stubApi({
      '/auth/me': me({ role: 'recruiter', organization: 'Hill College' }),
      '/health': HEALTH,
      '/jobs': { body: [] },
    })
    renderAt('/jobs')
    expect(await screen.findByRole('link', { name: 'Institute' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Admin' })).toBeNull()
  })
})
