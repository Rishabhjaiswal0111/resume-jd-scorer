import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { PracticeQuestion, PracticeView } from './api'
import { PracticeList } from './PracticeList'

function question(
  key: string,
  focus: PracticeQuestion['focus'],
  extra: Partial<PracticeQuestion> = {},
): PracticeQuestion {
  return {
    key,
    focus,
    question: `Question ${key}?`,
    good_answer: ['A real example', 'The result'],
    requirement: focus === 'general' ? null : `Requirement ${key}`,
    found: focus === 'general' ? null : 'Two years of SQL',
    practised: false,
    notes: null,
    ...extra,
  }
}

const VIEW: PracticeView = {
  status: 'ready',
  locked: 0,
  notes_allowed: true,
  practised: 1,
  total: 4,
  questions: [
    question('c_gap', 'prepare'),
    question('c_sql', 'show', { practised: true }),
    question('q_intro', 'general'),
    question('q_why_company', 'general'),
  ],
}

function withQuery(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

function stubOk(view: PracticeView = VIEW) {
  const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(view), { status: 200 }))
  vi.stubGlobal('fetch', fetch)
  return fetch
}

afterEach(() => vi.unstubAllGlobals())

describe('PracticeList', () => {
  it('groups questions by what the resume shows, gaps first, with the count', () => {
    withQuery(<PracticeList view={VIEW} base="/me/jobs/o1" />)
    expect(screen.getByText('Practised 1 of 4')).toBeInTheDocument()
    const groups = screen.getAllByRole('region').map((r) => r.getAttribute('aria-label'))
    expect(groups).toEqual(['To work on', 'Strengths', 'Always asked'])
    const gaps = within(screen.getByRole('region', { name: 'To work on' }))
    expect(gaps.getByText('Question c_gap?')).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Practised: Question c_sql?' })).toBeChecked()
  })

  it('ticks a question practised', async () => {
    const fetch = stubOk()
    withQuery(<PracticeList view={VIEW} base="/me/jobs/o1" />)
    fireEvent.click(screen.getByRole('checkbox', { name: 'Practised: Question c_gap?' }))
    await waitFor(() => expect(fetch).toHaveBeenCalled())
    const [url, init] = fetch.mock.calls[0]! as [string, RequestInit]
    expect(url).toBe('/api/v1/me/jobs/o1/practice/c_gap')
    expect(init.method).toBe('PATCH')
    expect(JSON.parse(init.body as string)).toEqual({ practised: true })
  })

  it('opens a question: what a good answer shows, the resume, and private notes', async () => {
    const fetch = stubOk()
    withQuery(<PracticeList view={VIEW} base="/me/jobs/o1" />)
    fireEvent.click(screen.getByRole('button', { name: /Question c_gap\?/ }))
    expect(screen.getByText('A good answer shows')).toBeInTheDocument()
    expect(screen.getByText('Two years of SQL')).toBeInTheDocument()
    const save = screen.getByRole('button', { name: 'Save' })
    expect(save).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Your answer (only you see it)'), {
      target: { value: 'At Marico I audited 40 outlets.' },
    })
    fireEvent.click(save)
    await waitFor(() => expect(fetch).toHaveBeenCalled())
    const [url, init] = fetch.mock.calls[0]! as [string, RequestInit]
    expect(url).toBe('/api/v1/me/jobs/o1/practice/c_gap')
    expect(JSON.parse(init.body as string)).toEqual({ notes: 'At Marico I audited 40 outlets.' })
  })
})
