import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import pack from './__fixtures__/pack-sales-salesforce.json'
import type { PrepPack } from './api'
import { CandidateAccess } from './CandidateAccess'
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
