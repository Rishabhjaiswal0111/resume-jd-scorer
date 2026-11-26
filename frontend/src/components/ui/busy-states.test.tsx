import { render, screen } from '@testing-library/react'
import { Plus } from 'lucide-react'
import { describe, expect, it } from 'vitest'

import { Button } from './button'
import { ProgressBar, WorkInProgress } from './progress'

describe('Button pending', () => {
  it('is disabled, busy and says what it is doing', () => {
    render(
      <Button pending pendingText="Publishing…">
        <Plus aria-hidden />
        Publish
      </Button>,
    )
    const button = screen.getByRole('button', { name: 'Publishing…' })
    expect(button).toBeDisabled()
    expect(button).toHaveAttribute('aria-busy', 'true')
  })

  it('keeps its words when no pending text is given (the icon becomes the spinner)', () => {
    render(
      <Button pending>
        <Plus aria-hidden />
        Save
      </Button>,
    )
    const button = screen.getByRole('button', { name: 'Save' })
    expect(button).toBeDisabled()
    expect(button.querySelectorAll('svg')).toHaveLength(1)
  })

  it('is an ordinary button otherwise', () => {
    render(<Button>Save</Button>)
    const button = screen.getByRole('button', { name: 'Save' })
    expect(button).toBeEnabled()
    expect(button).not.toHaveAttribute('aria-busy')
  })
})

describe('ProgressBar', () => {
  it('reports how far along when the total is known', () => {
    render(<ProgressBar label="Reading sites" value={34} max={70} />)
    const bar = screen.getByRole('progressbar', { name: 'Reading sites' })
    expect(bar).toHaveAttribute('aria-valuenow', '34')
    expect(bar).toHaveAttribute('aria-valuemax', '70')
  })

  it('has no value when the end is not known', () => {
    render(<ProgressBar label="Scoring" />)
    expect(screen.getByRole('progressbar', { name: 'Scoring' })).not.toHaveAttribute(
      'aria-valuenow',
    )
  })

  it('shows the count beside the title', () => {
    render(
      <WorkInProgress
        title="Reading the companies’ careers sites…"
        value={3}
        max={8}
        count="3 of 8"
      />,
    )
    expect(screen.getByText('3 of 8')).toBeInTheDocument()
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '3')
  })
})
