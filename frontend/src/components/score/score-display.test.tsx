import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { SCORE_DISPLAY_KEY } from './score-display'
import { ScoreDisplayProvider } from './score-display-provider'
import { ScoreDisplayToggle } from './score-display-toggle'
import { ScoreRing } from './score-ring'

function renderRings() {
  return render(
    <ScoreDisplayProvider>
      <ScoreDisplayToggle />
      <ScoreRing score="77" verdict="Strong fit" />
      <ScoreRing score="49" verdict="Not eligible" size="sm" />
    </ScoreDisplayProvider>,
  )
}

afterEach(() => localStorage.clear())

describe('score display', () => {
  it('shows numbers by default', () => {
    renderRings()
    expect(screen.getByRole('img', { name: 'Score 77 out of 100' })).toHaveTextContent('77')
    expect(screen.getByRole('radio', { name: 'Score' })).toBeChecked()
  })

  it('switches every ring to fit labels, with no number left in the page', () => {
    const { container } = renderRings()
    fireEvent.click(screen.getByRole('radio', { name: 'Fit' }))
    expect(screen.getByRole('img', { name: 'Strong fit' })).toHaveTextContent('Strong fit')
    expect(screen.getByRole('img', { name: 'Not eligible' })).toBeInTheDocument()
    expect(container).not.toHaveTextContent(/\d/)
  })

  it('remembers the choice in this browser', () => {
    const first = renderRings()
    fireEvent.click(screen.getByRole('radio', { name: 'Fit' }))
    expect(localStorage.getItem(SCORE_DISPLAY_KEY)).toBe('label')
    first.unmount()

    renderRings()
    expect(screen.getByRole('radio', { name: 'Fit' })).toBeChecked()
    expect(screen.queryByText('77')).not.toBeInTheDocument()
  })
})
