import { describe, expect, it } from 'vitest'

import { fitBand, fitLabel } from './score-band'

describe('fitLabel', () => {
  it('uses the backend verdict when there is one', () => {
    expect(fitLabel('77', 'Strong fit')).toBe('Strong fit')
    // A failed knock-out caps the score at 49: only the verdict knows it's "Not eligible".
    expect(fitLabel('49', 'Not eligible')).toBe('Not eligible')
  })

  it('falls back to the score band, same thresholds as the backend (75 / 50)', () => {
    expect(fitLabel('75')).toBe('Strong fit')
    expect(fitLabel('74')).toBe('Possible fit')
    expect(fitLabel(50)).toBe('Possible fit')
    expect(fitLabel('49')).toBe('Weak fit')
    expect(fitLabel(null)).toBeNull()
  })

  it('colours "Not eligible" as a weak band', () => {
    expect(fitBand('49', 'Not eligible')).toBe('weak')
    expect(fitBand('80', null)).toBe('strong')
  })
})
