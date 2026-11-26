import { describe, expect, it } from 'vitest'

import { formatClosing } from './format'

describe('formatClosing', () => {
  const now = new Date(2026, 10, 26, 10, 0) // 26 Nov, 10:00 local

  it('counts whole days to the closing day', () => {
    expect(formatClosing(new Date(2026, 10, 26, 23, 59).toISOString(), now)).toBe('closes today')
    expect(formatClosing(new Date(2026, 10, 27, 9, 0).toISOString(), now)).toBe('closes tomorrow')
    expect(formatClosing(new Date(2026, 11, 3, 23, 59).toISOString(), now)).toBe('7 days left')
    expect(formatClosing(new Date(2027, 0, 30).toISOString(), now)).toMatch(/^closes /)
  })

  it('says closed once the moment has passed', () => {
    expect(formatClosing(new Date(2026, 10, 26, 9, 0).toISOString(), now)).toBe('closed')
  })
})
