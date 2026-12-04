import { describe, expect, it } from 'vitest'

import { formatDaysAgo } from '@/lib/format'

import { EMPTY_FILTERS, filtersToParams, paramsToFilters, viewOf } from './api'
import { monthlyCredits } from './global-search-api'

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

describe('the three Openings tabs', () => {
  it('company openings by default, Global search by origin, Published wins', () => {
    expect(viewOf(EMPTY_FILTERS)).toBe('companies')
    const global = paramsToFilters(new URLSearchParams('origin=global&q=fresher'))
    expect(viewOf(global)).toBe('global')
    expect(filtersToParams(global).toString()).toBe('q=fresher&origin=global')
    expect(viewOf({ ...global, published: true })).toBe('published')
  })
})

describe('Global search credits a month', () => {
  it('searches x pages x runs in 30 days, blank searches not counted', () => {
    const f = { queries: ['a', 'b', ' '], pages_per_query: 2, every_hours: 24 }
    expect(monthlyCredits(f)).toBe(120)
    expect(monthlyCredits({ ...f, every_hours: 48 })).toBe(60)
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
