import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { TeamPractice } from './api'
import { TeamPracticeCard } from './TeamPracticeCard'

const FAILED: TeamPractice = {
  status: 'failed',
  questions: [],
  shown: true,
  error_message: 'Timed out waiting for the model’s answer.',
}

afterEach(() => vi.unstubAllGlobals())

describe('TeamPracticeCard', () => {
  it('says why writing failed and retries it', async () => {
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(FAILED), { status: 200 }))
      .mockResolvedValue(
        new Response(JSON.stringify({ ...FAILED, status: 'queued', error_message: null })),
      )
    vi.stubGlobal('fetch', fetch)
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <TeamPracticeCard jobId="j1" />
      </QueryClientProvider>,
    )
    expect(await screen.findByRole('alert')).toHaveTextContent('Timed out waiting')
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(screen.getByText('Writing questions…')).toBeInTheDocument())
    const [url, init] = fetch.mock.calls[1]! as [string, RequestInit]
    expect(url).toBe('/api/v1/jobs/j1/practice/retry')
    expect(init.method).toBe('POST')
  })
})
