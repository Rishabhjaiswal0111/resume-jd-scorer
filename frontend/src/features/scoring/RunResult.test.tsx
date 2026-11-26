import { render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { SCORE_DISPLAY_KEY } from '@/components/score/score-display'
import { ScoreDisplayProvider } from '@/components/score/score-display-provider'

import run from './__fixtures__/run-weak-fit.json'
import type { RunDetail } from './api'
import { RunResult } from './RunResult'

// A real demo run (DevOps Engineer, 40 / Weak fit) with an overlap adjustment.
const RUN = run as RunDetail

function renderRun(mode: 'number' | 'label') {
  localStorage.setItem(SCORE_DISPLAY_KEY, mode)
  return render(
    <ScoreDisplayProvider>
      <RunResult run={RUN} />
    </ScoreDisplayProvider>,
  )
}

afterEach(() => localStorage.clear())

describe('scorecard', () => {
  it('shows the score, points and adjustment with numbers on', () => {
    renderRun('number')
    expect(screen.getByRole('img', { name: 'Score 40 out of 100' })).toHaveTextContent('40')
    expect(screen.getByText('Match score')).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'Points' })).toBeInTheDocument()
    expect(screen.getAllByText('6.42 / 12.85').length).toBeGreaterThan(0)
    expect(screen.getByText(/Overlap adjustment \+1\.665 points/)).toBeInTheDocument()
  })

  it('hides every score number, including inside Scoring details, with numbers off', () => {
    const { container } = renderRun('label')
    const ring = screen.getByRole('img', { name: 'Weak fit' })
    expect(ring).toHaveTextContent('Weak fit')
    expect(within(ring).queryByText('40')).not.toBeInTheDocument()
    expect(screen.getByText('Match')).toBeInTheDocument()
    expect(screen.queryByRole('columnheader', { name: 'Points' })).not.toBeInTheDocument()
    expect(screen.getByText(/Overlap adjustment: 2 criteria/)).toBeInTheDocument()
    // No "earned / weight", no "+N points", no bare score anywhere on the scorecard.
    // ("Must-haves 1 / 5" stays: it counts requirements, it isn't a score.)
    for (const c of RUN.criteria)
      expect(container).not.toHaveTextContent(`${c.earned} / ${c.weight}`)
    expect(container).not.toHaveTextContent(/points/i)
    expect(screen.queryByText('40')).not.toBeInTheDocument()
  })
})
