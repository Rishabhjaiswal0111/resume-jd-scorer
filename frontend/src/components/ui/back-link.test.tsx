import { fireEvent, render, screen } from '@testing-library/react'
import { createMemoryRouter, Link, RouterProvider, useLocation } from 'react-router'
import { describe, expect, it } from 'vitest'

import { useFromHere } from '@/lib/navigation'

import { BackLink } from './back-link'

function Where() {
  const location = useLocation()
  return <p data-testid="where">{location.pathname + location.search}</p>
}

/** A search page that opens a candidate page, as the app does. */
function renderFlow(start: string) {
  function SearchPage() {
    const fromHere = useFromHere('Search results')
    return (
      <>
        <Where />
        <Link to="/jobs/j1/candidates/c1" state={fromHere}>
          Open candidate
        </Link>
      </>
    )
  }
  function CandidatePage() {
    return (
      <>
        <BackLink fallback={{ to: '/jobs/j1', label: 'Backend Engineer' }} />
        <Where />
      </>
    )
  }
  const router = createMemoryRouter(
    [
      { path: '/search', element: <SearchPage /> },
      { path: '/jobs/j1', element: <Where /> },
      { path: '/jobs/j1/candidates/c1', element: <CandidatePage /> },
    ],
    { initialEntries: [start] },
  )
  render(<RouterProvider router={router} />)
}

describe('BackLink', () => {
  it('returns to the page it was opened from, query included', () => {
    renderFlow('/search?q=react')
    fireEvent.click(screen.getByText('Open candidate'))
    const back = screen.getByRole('link', { name: 'Search results' })
    expect(back).toHaveAttribute('href', '/search?q=react')
    fireEvent.click(back)
    expect(screen.getByTestId('where')).toHaveTextContent('/search?q=react')
  })

  it('falls back to the parent page when opened directly (pasted URL, new tab)', () => {
    renderFlow('/jobs/j1/candidates/c1')
    const back = screen.getByRole('link', { name: 'Backend Engineer' })
    expect(back).toHaveAttribute('href', '/jobs/j1')
    fireEvent.click(back)
    expect(screen.getByTestId('where')).toHaveTextContent('/jobs/j1')
  })

  it('renders nothing with no origin and no fallback', () => {
    const router = createMemoryRouter([{ path: '/', element: <BackLink /> }])
    const { container } = render(<RouterProvider router={router} />)
    expect(container).toBeEmptyDOMElement()
  })
})
