import type { OpeningCreate, OpeningDetail, OpeningInput } from './api'

/** Matches the backend's minimum: enough for a candidate to judge the role. */
export const MIN_DESCRIPTION_CHARS = 50

export const JOB_TYPES = ['Full time', 'Internship', 'Contract', 'Part time']

/** A date `days` from today as YYYY-MM-DD in the viewer's time zone. */
export function dayFromToday(days: number): string {
  const d = new Date()
  d.setDate(d.getDate() + days)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

export function blankOpening(): OpeningCreate {
  return {
    title: '',
    company: '',
    sector: '',
    location: '',
    url: '',
    employment_type: 'Full time',
    department: null,
    closes_on: dayFromToday(30),
    description: '',
    publish: true,
  }
}

/** The form's starting values for an opening being edited. */
export function openingFields(o: OpeningDetail): OpeningInput {
  const closes = o.closes_at ? new Date(o.closes_at) : null
  const pad = (n: number) => String(n).padStart(2, '0')
  return {
    title: o.title,
    company: o.company,
    sector: o.sector,
    location: o.location,
    url: o.url,
    employment_type: o.employment_type ?? null,
    department: o.department ?? null,
    closes_on: closes
      ? `${closes.getFullYear()}-${pad(closes.getMonth() + 1)}-${pad(closes.getDate())}`
      : dayFromToday(30),
    description: o.description ?? '',
  }
}

/** Why an opening no longer takes applications, in words (API `closed_reason`). */
export const CLOSED_REASONS: Record<string, { team: string; candidate: string }> = {
  gone_from_site: {
    team: 'Gone from the company’s careers site',
    candidate: 'No longer open',
  },
  closed_by_team: {
    team: 'Closed by your team',
    candidate: 'No longer open',
  },
  past_closing_date: {
    team: 'Its last day to apply has passed',
    candidate: 'Applications closed',
  },
}

export function closedText(reason: string | null | undefined, who: 'team' | 'candidate'): string {
  return (reason && CLOSED_REASONS[reason]?.[who]) || 'No longer open'
}

/** Where an opening's link goes: the company's careers site, or the page to apply on. */
export const linkLabel = (o: { origin: string }) =>
  o.origin === 'careers' ? 'Careers page' : 'Apply page'
