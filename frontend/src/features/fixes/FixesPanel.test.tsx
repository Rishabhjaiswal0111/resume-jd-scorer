import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { FixesPanel } from './FixesPanel'

function withProviders(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <MemoryRouter>
      <QueryClientProvider client={client}>{ui}</QueryClientProvider>
    </MemoryRouter>,
  )
}

function stubFetch(...answers: { status?: number; body: unknown }[]) {
  const queue = [...answers]
  const fetch = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => {
    const next = queue.shift() ?? answers[answers.length - 1]!
    return new Response(JSON.stringify(next.body), { status: next.status ?? 200 })
  })
  vi.stubGlobal('fetch', fetch)
  return fetch
}

afterEach(() => vi.unstubAllGlobals())

const FIX = {
  key: 'c_sql',
  requirement: 'SQL for reporting',
  outcome: 'missing',
  suggestion: 'Rewrote the sales dashboard queries in SQL',
  place: 'Projects',
  only_if: 'Only if you wrote the SQL yourself',
}

describe('resume fixes', () => {
  it('asks for fixes once, on request', async () => {
    const fetch = stubFetch(
      { body: { status: 'none', fixes: [], locked: 0, message: null } },
      { status: 202, body: { status: 'queued', fixes: [], locked: 0, message: null } },
    )
    withProviders(<FixesPanel base="/me/tracked/j1" scored />)
    fireEvent.click(await screen.findByRole('button', { name: /Show how to fix my resume/ }))
    expect(await screen.findByText('Writing fixes for this job…')).toBeInTheDocument()
    const post = fetch.mock.calls.find(([, init]) => init?.method === 'POST')!
    expect(String(post[0])).toBe('/api/v1/me/tracked/j1/fixes')
  })

  it('shows Free one fix and how many more are on Standard', async () => {
    stubFetch({ body: { status: 'ready', fixes: [FIX], locked: 4, message: null } })
    withProviders(<FixesPanel base="/me/tracked/j1" scored />)
    expect(await screen.findByText(FIX.suggestion)).toBeInTheDocument()
    expect(screen.getByText('Missing')).toBeInTheDocument()
    expect(screen.getByText(/Projects · Only if you wrote the SQL yourself/)).toBeInTheDocument()
    expect(screen.getByText(/4 more fixes on/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Standard' })).toHaveAttribute('href', '/my/plan')
  })

  it('says plainly when the institute’s plan leaves it out', async () => {
    stubFetch({
      status: 403,
      body: { error: { code: 'FEATURE_NOT_IN_PLAN', message: 'x', details: {} } },
    })
    withProviders(<FixesPanel base="/me/jobs/o1" scored />)
    expect(await screen.findByText('Not on your institute’s plan')).toBeInTheDocument()
  })
})
