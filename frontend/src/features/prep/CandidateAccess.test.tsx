import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import pack from './__fixtures__/pack-sales-salesforce.json'
import type { PrepPack } from './api'
import { CandidateAccess, HideButton } from './CandidateAccess'
import { NewsList } from './items'
import { ItemActionsContext } from './video-player'

const BASE = pack as PrepPack

function withQuery(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

function packWith(review: Partial<PrepPack['review']>, extra: Partial<PrepPack> = {}): PrepPack {
  return { ...BASE, review: { ...BASE.review, ...review }, ...extra }
}

afterEach(() => vi.unstubAllGlobals())

describe('CandidateAccess', () => {
  it('says candidates see nothing until approved, and approves the shown material', async () => {
    const fetch = vi
      .fn()
      .mockResolvedValue(
        new Response(JSON.stringify(packWith({ candidates_see: 'approved' })), { status: 200 }),
      )
    vi.stubGlobal('fetch', fetch)
    withQuery(<CandidateAccess jobId="j1" pack={packWith({ candidates_see: 'nothing' })} />)
    expect(screen.getByText(/Candidates see nothing yet/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Approve for candidates' }))
    await waitFor(() => expect(fetch).toHaveBeenCalled())
    expect(fetch.mock.calls[0]![0]).toBe('/api/v1/jobs/j1/prep/approve')
  })

  it('explains an older approval, and needs no approval when review is off', () => {
    const { rerender } = withQuery(
      <CandidateAccess
        jobId="j1"
        pack={packWith({ candidates_see: 'approved_older', approved_at: '2026-11-20T10:00:00Z' })}
      />,
    )
    expect(screen.getByText(/still see the version you approved/)).toBeInTheDocument()
    rerender(
      <QueryClientProvider client={new QueryClient()}>
        <CandidateAccess
          jobId="j1"
          pack={packWith({ required: false, candidates_see: 'latest' })}
        />
      </QueryClientProvider>,
    )
    expect(screen.getByText(/newest material as soon as/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve for candidates' })).toBeNull()
  })

  it('lists candidate reports with their reasons, and hidden items', () => {
    const item = BASE.topics[0]!.news[0]!
    withQuery(
      <CandidateAccess
        jobId="j1"
        pack={packWith(
          { candidates_see: 'approved' },
          {
            reports: [
              {
                title: 'Clickbait video',
                url: 'https://www.youtube.com/watch?v=abc123DEF45',
                kind: 'video',
                count: 2,
                reasons: ['inappropriate', 'misleading'],
                last_at: '2026-11-25T10:00:00Z',
                hidden: false,
              },
            ],
            hidden: [item],
          },
        )}
      />,
    )
    const reports = screen.getByText('Reported by candidates').closest('section')!
    expect(within(reports).getByText(/2 candidates: inappropriate, misleading/)).toBeTruthy()
    expect(within(reports).getByRole('button', { name: 'Hide' })).toBeTruthy()
    expect(screen.getByText('Hidden from candidates (1)')).toBeInTheDocument()
  })
})

describe('item actions', () => {
  it('sit outside the item link, so using them never opens the item', () => {
    const item = BASE.topics[0]!.news[0]!
    render(
      <ItemActionsContext.Provider value={(i) => <button type="button">Hide {i.title}</button>}>
        <NewsList items={[item]} />
      </ItemActionsContext.Provider>,
    )
    const action = screen.getByRole('button', { name: `Hide ${item.title}` })
    expect(action.closest('a')).toBeNull()
    expect(screen.getByRole('link').closest('li')).toContainElement(action)
  })
})

describe('what candidates see: sections, show nothing, block', () => {
  function stubOk(body: unknown = packWith({ candidates_see: 'approved' })) {
    const fetch = vi
      .fn()
      .mockImplementation(async () => new Response(JSON.stringify(body), { status: 200 }))
    vi.stubGlobal('fetch', fetch)
    return fetch
  }
  const sent = (fetch: ReturnType<typeof vi.fn>, i = 0) => ({
    url: fetch.mock.calls[i]![0] as string,
    method: (fetch.mock.calls[i]![1] as RequestInit).method,
    body: JSON.parse(((fetch.mock.calls[i]![1] as RequestInit).body as string) ?? 'null'),
  })

  it('switches a section off for candidates', async () => {
    const fetch = stubOk()
    withQuery(<CandidateAccess jobId="j1" pack={packWith({}, { hidden_sections: ['updates'] })} />)
    expect(screen.getByRole('checkbox', { name: 'Company news' })).not.toBeChecked()
    fireEvent.click(screen.getByRole('checkbox', { name: 'Role interview videos' }))
    await waitFor(() => expect(fetch).toHaveBeenCalled())
    const call = sent(fetch)
    expect(call.url).toBe('/api/v1/jobs/j1')
    expect(call.method).toBe('PATCH')
    expect([...call.body.prep_hidden_sections].sort()).toEqual(['role', 'updates'])
  })

  it('shows nothing at all when prep is switched off', async () => {
    const fetch = stubOk()
    const { rerender } = withQuery(<CandidateAccess jobId="j1" pack={packWith({})} />)
    fireEvent.click(screen.getByRole('radio', { name: 'Show nothing' }))
    await waitFor(() => expect(fetch).toHaveBeenCalled())
    expect(sent(fetch).body).toEqual({ prep_shown: false })
    rerender(
      <QueryClientProvider client={new QueryClient()}>
        <CandidateAccess jobId="j1" pack={packWith({}, { shown: false })} />
      </QueryClientProvider>,
    )
    expect(screen.getByText('Candidates see no prep material for this job.')).toBeInTheDocument()
    expect(screen.queryByRole('checkbox')).toBeNull()
  })

  it('blocks an item for every job, and lists blocked links with Allow again', async () => {
    const item = BASE.topics[0]!.news[0]!
    const fetch = stubOk()
    withQuery(<HideButton jobId="j1" url={item.url} />)
    fireEvent.click(screen.getByRole('button', { name: 'Block' }))
    await waitFor(() => expect(fetch).toHaveBeenCalled())
    expect(sent(fetch)).toMatchObject({
      url: '/api/v1/jobs/j1/prep/blocked',
      method: 'POST',
      body: { url: item.url },
    })

    const list = stubOk([
      {
        url: item.url,
        title: 'Blocked article',
        kind: 'news',
        blocked_at: '2026-11-25T10:00:00Z',
        blocked_by: 'Rita',
        job_title: 'Sales Lead',
      },
    ])
    withQuery(<CandidateAccess jobId="j1" pack={packWith({}, { blocked: [item] })} />)
    const summary = screen.getByText(/Blocked for every job \(1 in this pack\)/)
    const details = summary.closest('details')!
    details.open = true
    fireEvent(details, new Event('toggle'))
    expect(await screen.findByText('Blocked article')).toBeInTheDocument()
    expect(screen.getByText(/by Rita on Sales Lead/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Allow again' }))
    await waitFor(() =>
      expect(
        list.mock.calls.some(
          ([u, init]) =>
            String(u).startsWith('/api/v1/prep/blocked?') &&
            (init as RequestInit)?.method === 'DELETE',
        ),
      ).toBe(true),
    )
  })
})
