import { fireEvent, render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import pack from './__fixtures__/pack-sales-salesforce.json'
import type { PrepPack } from './api'
import { formatCount, formatDuration, formatMoney, formatViews } from './format'
import { PrepPackView } from './PrepPackView'

// A real pack: the demo "Account Executive" job with its company set to Salesforce,
// gathered live on 2026-11-24 (Wikidata + Wikipedia + Google News; no YouTube key).
const LIVE = pack as PrepPack

// One video in the shape the API returns (no key yet to record a real one).
const WITH_VIDEO: PrepPack = {
  ...LIVE,
  role_videos: [
    {
      id: '00000000-0000-0000-0000-0000000000f1',
      kind: 'video',
      title: 'Account executive interview questions <b>explained</b>',
      url: 'https://www.youtube.com/watch?v=abc123DEF45',
      source_name: 'Prep Channel',
      published_at: '2025-06-01T00:00:00Z',
      thumbnail_url: 'https://i.ytimg.com/vi/abc123DEF45/mqdefault.jpg',
      duration_seconds: 754,
      view_count: 1_200_000,
    },
  ],
}

function section(name: string) {
  return screen.getByRole('heading', { name }).closest('div')!.parentElement!
}

describe('company section', () => {
  it('shows the profile with dated figures and its sources', () => {
    render(<PrepPackView pack={LIVE} roleTitle="Account Executive" />)
    const about = section('About Salesforce')
    expect(within(about).getByText('American cloud-based software company.')).toBeInTheDocument()
    expect(within(about).getByText(/develops customer relationship management/)).toBeInTheDocument()
    const facts = about.querySelector('dl')!
    expect(within(facts).getByText('Marc Benioff')).toBeInTheDocument()
    expect(within(facts).getByText('CRM · New York Stock Exchange')).toBeInTheDocument()
    // Every figure says how old it is.
    expect(within(facts).getByText('(as of 2019)')).toBeInTheDocument()
    expect(within(facts).getAllByText('(as of 2024)')).toHaveLength(2)
    expect(within(about).getByRole('link', { name: 'Wikipedia' })).toHaveAttribute(
      'href',
      'https://en.wikipedia.org/wiki/Salesforce',
    )
    // No recruiter control for viewers without one (the candidate portal).
    expect(within(about).queryByRole('button', { name: /Not this company/ })).toBeNull()
  })

  it('groups key results by theme', () => {
    render(<PrepPackView pack={LIVE} roleTitle="Account Executive" />)
    const about = section('About Salesforce')
    for (const theme of ['Finances & funding', 'Launches & products', 'Leadership & strategy'])
      expect(within(about).getByRole('heading', { name: theme })).toBeInTheDocument()
    expect(
      within(about).getByText('Salesforce Delivers Record Second Quarter Fiscal 2027 Results'),
    ).toBeInTheDocument()
  })

  it('lets the recruiter hide a wrong match and show it again', () => {
    const onHide = vi.fn()
    const { rerender } = render(
      <PrepPackView pack={LIVE} roleTitle="Account Executive" onHideProfile={onHide} />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Not this company? Hide' }))
    expect(onHide).toHaveBeenCalledOnce()

    const onShow = vi.fn()
    const hidden = { ...LIVE, company_profile: null, company_profile_hidden: true }
    rerender(<PrepPackView pack={hidden} roleTitle="Account Executive" onShowProfile={onShow} />)
    fireEvent.click(screen.getByRole('button', { name: 'Show it again' }))
    expect(onShow).toHaveBeenCalledOnce()
    // The key-results news stays.
    expect(screen.getByRole('heading', { name: 'Finances & funding' })).toBeInTheDocument()
  })
})

describe('prep pack', () => {
  it('opens every outside link safely in a new tab', () => {
    render(<PrepPackView pack={WITH_VIDEO} roleTitle="Account Executive" />)
    const links = screen.getAllByRole('link')
    expect(links.length).toBeGreaterThan(10)
    for (const link of links) {
      expect(link).toHaveAttribute('target', '_blank')
      expect(link.getAttribute('rel')).toContain('noopener')
      expect(link.getAttribute('rel')).toContain('noreferrer')
    }
  })

  it('shows a video with duration and views, and its title as plain text', () => {
    render(<PrepPackView pack={WITH_VIDEO} roleTitle="Account Executive" />)
    const video = screen.getByRole('link', { name: /Account executive interview questions/ })
    expect(video).toHaveAttribute('href', 'https://www.youtube.com/watch?v=abc123DEF45')
    expect(within(video).getByText('12:34')).toBeInTheDocument()
    expect(within(video).getByText(/Prep Channel · 1\.2M views/)).toBeInTheDocument()
    expect(within(video).getByText('Account executive interview questions <b>explained</b>'))
  })

  it('says plainly when a pack is empty', () => {
    const empty: PrepPack = {
      ...LIVE,
      company_profile: null,
      company_updates: [],
      topics: [],
      role_videos: [],
    }
    render(<PrepPackView pack={empty} roleTitle="Teacher" />)
    expect(screen.getByText('Nothing found yet')).toBeInTheDocument()
  })
})

describe('formatting', () => {
  it('formats durations, views, money and headcounts', () => {
    expect(formatDuration(59)).toBe('0:59')
    expect(formatDuration(3723)).toBe('1:02:03')
    expect(formatViews(1)).toBe('1 view')
    expect(formatMoney(37_895_000_000, 'USD')).toMatch(/37\.9B/)
    expect(formatMoney(5_000_000, 'Some Dollar')).toBe('5M Some Dollar')
    expect(formatCount(35_000)).toBe('35K')
  })
})
