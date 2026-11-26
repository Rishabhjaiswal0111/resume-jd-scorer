import { describe, expect, it } from 'vitest'

import { formatDaysAgo } from '@/lib/format'

import { EMPTY_FILTERS, filtersToParams, paramsToFilters } from './api'

describe('opening filters in the URL', () => {
  it('round-trips and leaves defaults out', () => {
    const filters = {
      ...EMPTY_FILTERS,
      q: 'analyst mumbai',
      track: 'mba',
      family: 'business_analyst',
      mba: true,
      page: 2,
    }
    const params = filtersToParams(filters)
    expect(params.toString()).toBe(
      'q=analyst+mumbai&track=mba&family=business_analyst&mba=true&page=2',
    )
    expect(paramsToFilters(params)).toEqual(filters)
    expect(filtersToParams(EMPTY_FILTERS).toString()).toBe('')
  })

  it('ignores a bad page number', () => {
    expect(paramsToFilters(new URLSearchParams('page=-3')).page).toBe(0)
    expect(paramsToFilters(new URLSearchParams('page=abc')).page).toBe(0)
  })
})

describe('formatDaysAgo', () => {
  const now = new Date(2026, 10, 26, 15, 0)
  it('says today / yesterday / N days ago by calendar day', () => {
    expect(formatDaysAgo(new Date(2026, 10, 26, 1, 0).toISOString(), now)).toBe('today')
    expect(formatDaysAgo(new Date(2026, 10, 25, 23, 0).toISOString(), now)).toBe('yesterday')
    expect(formatDaysAgo(new Date(2026, 10, 21, 9, 0).toISOString(), now)).toBe('5 days ago')
  })
})
