import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ResumesCard } from './parts'

/** A student's resume library: PDF only (checked before upload), preview, remove. */

type Route = { status?: number; body: unknown }

function stubApi(routes: Record<string, Route>) {
  const fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = String(input).replace(/^\/api\/v1/, '')
    const hit = routes[`${init?.method ?? 'GET'} ${path}`] ??
      routes[path] ?? { status: 404, body: { error: { code: 'NOT_FOUND', message: 'x' } } }
    return new Response(JSON.stringify(hit.body), { status: hit.status ?? 200 })
  })
  vi.stubGlobal('fetch', fetch)
  return fetch
}

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <ResumesCard />
    </QueryClientProvider>,
  )
}

afterEach(() => vi.unstubAllGlobals())

const R1 = {
  id: 'r1',
  filename: 'riya_resume.pdf',
  uploaded_at: '2026-12-01T00:00:00Z',
  headline: null,
  is_default: true,
  jobs: 2,
}
const R2 = { ...R1, id: 'r2', filename: 'riya_marketing.pdf', is_default: false, jobs: 0 }
const PLAN = { body: { limits: { resumes: 5 } } }

const pick = (files: File[]) =>
  fireEvent.change(screen.getByLabelText('Add another resume'), { target: { files } })
const uploads = (fetch: ReturnType<typeof stubApi>) =>
  fetch.mock.calls.filter(([, init]) => init?.method === 'POST')

describe('a student resume library', () => {
  it('refuses anything but one PDF before uploading', async () => {
    const fetch = stubApi({ '/me/resumes': { body: [R1] }, '/me/plan': PLAN })
    show()
    await screen.findByText('riya_resume.pdf')
    expect(screen.getByText('PDF only, up to 10 MB')).toBeInTheDocument()

    pick([new File(['x'], 'resume.docx', { type: 'application/msword' })])
    expect(screen.getByRole('alert')).toHaveTextContent('We only take PDF resumes for now')
    pick([new File([''], 'empty.pdf', { type: 'application/pdf' })])
    expect(screen.getByRole('alert')).toHaveTextContent('This file is empty')
    pick([
      new File(['%PDF-'], 'a.pdf', { type: 'application/pdf' }),
      new File(['%PDF-'], 'b.pdf', { type: 'application/pdf' }),
    ])
    expect(screen.getByRole('alert')).toHaveTextContent('Add one resume at a time')
    const big = new File(['%PDF-'], 'big.pdf', { type: 'application/pdf' })
    Object.defineProperty(big, 'size', { value: 11 * 1024 * 1024 })
    pick([big])
    expect(screen.getByRole('alert')).toHaveTextContent('over 10 MB')
    expect(uploads(fetch)).toHaveLength(0) // nothing was sent
  })

  it("shows the API's reason when a PDF can't be read, and says when it's already there", async () => {
    const fetch = stubApi({
      '/me/resumes': { body: [R1] },
      '/me/plan': PLAN,
      'POST /me/resumes': {
        status: 422,
        body: { error: { code: 'PDF_SCANNED', message: 'We can’t find any text in this PDF' } },
      },
    })
    show()
    await screen.findByText('riya_resume.pdf')
    pick([new File(['%PDF-'], 'scan.pdf', { type: 'application/pdf' })])
    expect(await screen.findByRole('alert')).toHaveTextContent('We can’t find any text')

    fetch.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const post = init?.method === 'POST'
      const body = post ? R1 : String(input).endsWith('/me/plan') ? PLAN.body : [R1]
      return new Response(JSON.stringify(body), { status: post ? 201 : 200 })
    })
    pick([new File(['%PDF-'], 'riya_resume.pdf', { type: 'application/pdf' })])
    expect(await screen.findByRole('status')).toHaveTextContent(
      'riya_resume.pdf is already in your resumes.',
    )
  })

  it('previews a resume and removes one that is not the default', async () => {
    const fetch = stubApi({
      '/me/resumes': { body: [R1, R2] },
      '/me/plan': PLAN,
      '/me/resumes/r2': {
        body: { id: 'r2', filename: 'riya_marketing.pdf', page_count: 1, text: 'Riya Menon, MBA' },
      },
      'DELETE /me/resumes/r2': { body: [R1] },
    })
    show()
    await screen.findByText('riya_marketing.pdf')
    // The default has no Remove; the other has.
    expect(screen.queryByRole('button', { name: 'Remove riya_resume.pdf' })).toBeNull()

    fireEvent.click(screen.getAllByRole('button', { name: 'Preview' })[1]!)
    expect(await screen.findByLabelText('riya_marketing.pdf')).toHaveTextContent('Riya Menon, MBA')

    vi.spyOn(window, 'confirm').mockReturnValue(true)
    fireEvent.click(screen.getByRole('button', { name: 'Remove riya_marketing.pdf' }))
    await waitFor(() => expect(screen.queryByText('riya_marketing.pdf')).toBeNull())
    const del = fetch.mock.calls.find(([, init]) => init?.method === 'DELETE')!
    expect(String(del[0])).toBe('/api/v1/me/resumes/r2')
  })

  it('tells a Free student a new resume replaces theirs', async () => {
    stubApi({ '/me/resumes': { body: [R1] }, '/me/plan': { body: { limits: { resumes: 1 } } } })
    show()
    expect(
      await screen.findByText('PDF only, up to 10 MB · your plan keeps one: this replaces it'),
    ).toBeInTheDocument()
    expect(screen.queryByLabelText('Make it my default')).toBeNull()
  })
})
