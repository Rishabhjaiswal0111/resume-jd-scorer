import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch, isNotFound } from '@/lib/api/client'
import { queryKeys } from '@/lib/api/query-keys'
import type { components } from '@/lib/api/schema'

export type CompanyList = components['schemas']['CompanyList']
export type CompanyRow = components['schemas']['CompanyRow']
export type CompanyDetail = components['schemas']['CompanyDetail']
export type CompanyFields = components['schemas']['CompanyFields']
export type FetchSummary = components['schemas']['FetchSummary']
export type SyncRun = components['schemas']['SyncRun']
export type DetectResult = components['schemas']['DetectResult']
export type TestResult = components['schemas']['TestResult']

/** A new company before anything is filled in. */
export const BLANK_COMPANY: CompanyFields = {
  name: '',
  sector: '',
  source: 'greenhouse',
  enabled: true,
  board: null,
  tenant: null,
  pod: null,
  site: null,
  host: null,
  keywords: null,
  max_openings: null,
  max_pages: null,
  assume_region: false,
  careers_url: null,
  notes: null,
}

const POLL_MS = 4000
const BASE = '/openings/companies'

export const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

export function useCompanies() {
  return useQuery({
    queryKey: queryKeys.openingCompanies,
    queryFn: () => apiFetch<CompanyList>(BASE),
    refetchInterval: (q) => (q.state.data?.running ? POLL_MS : false),
  })
}

export function useCompany(key: string, poll = false) {
  return useQuery({
    queryKey: queryKeys.openingCompany(key),
    queryFn: () => apiFetch<CompanyDetail>(`${BASE}/${encodeURIComponent(key)}`),
    enabled: Boolean(key),
    retry: (count, error) => !isNotFound(error) && count < 2,
    refetchInterval: poll ? POLL_MS : false,
  })
}

function useRefresh() {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: queryKeys.openings })
}

export function useAddCompany() {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: (body: CompanyFields & { key?: string | null }) =>
      apiFetch<CompanyDetail>(BASE, json('POST', body)),
    onSuccess: () => void refresh(),
  })
}

export function useUpdateCompany(key: string) {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: (body: CompanyFields) =>
      apiFetch<CompanyDetail>(`${BASE}/${encodeURIComponent(key)}`, json('PUT', body)),
    onSuccess: () => void refresh(),
  })
}

export function useDetect() {
  return useMutation({
    mutationFn: (url: string) => apiFetch<DetectResult>(`${BASE}/detect`, json('POST', { url })),
  })
}

export function useTestCompany() {
  return useMutation({
    mutationFn: (body: CompanyFields) => apiFetch<TestResult>(`${BASE}/test`, json('POST', body)),
  })
}

export function useCheckNow(key: string) {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: () =>
      apiFetch<null>(`${BASE}/${encodeURIComponent(key)}/check`, { method: 'POST' }),
    onSuccess: () => void refresh(),
  })
}

/** Plain words for an error code from a careers site or Global search (FetchSummary). */
export function errorText(code: string | null | undefined): string {
  switch (code) {
    case null:
    case undefined:
      return ''
    case 'http_404':
      return 'The site says this page doesn’t exist: check the board / site name.'
    case 'rate_limited':
      return 'The site asked us to slow down (too many requests). It is retried next time.'
    case 'timeout':
      return 'The site didn’t answer in time.'
    case 'network':
      return 'Couldn’t connect to the site.'
    case 'bad_response':
      return 'The site answered with something that isn’t a job list.'
    case 'no_region_filter':
      return 'The site has no India location filter, so its openings can’t be narrowed to India.'
    case 'internal':
      return 'Something went wrong on our side reading this site.'
    case 'no_api_key':
      return 'Open Search has no API key set (JSEARCH_API_KEY), so nothing was searched.'
    case 'over_budget':
      return 'No Open Search credits left this month, so nothing was searched.'
    case 'http_401':
    case 'http_403':
      return 'Open Search was refused: check its API key.'
    default:
      return code.startsWith('http_') ? `The site answered with error ${code.slice(5)}.` : code
  }
}

export const SOURCE_LABELS: Record<string, string> = {
  greenhouse: 'Greenhouse',
  lever: 'Lever',
  ashby: 'Ashby',
  smartrecruiters: 'SmartRecruiters',
  workday: 'Workday',
  oracle: 'Oracle Recruiting',
  amazon: 'amazon.jobs',
  successfactors: 'SuccessFactors',
}

export const TRIGGER_LABELS: Record<string, string> = {
  auto: 'Scheduled',
  api: 'Sync latest data',
  cli: 'Command line',
  check: 'Check now', // a person ran one company (or Global search) now
}
