import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api/client'
import { queryKeys } from '@/lib/api/query-keys'
import type { components } from '@/lib/api/schema'

import { json, type TestResult } from './companies-api'

/** Global search (docs/adr/0017): job-board openings, set up apart from the company list. */
export type GlobalSearchDetail = components['schemas']['GlobalSearchDetail']
export type GlobalSearchFields = components['schemas']['GlobalSearchFields']

const BASE = '/openings/global-search'
const POLL_MS = 3000

/** The most credits it spends in 30 days on its schedule (each page of each search = 1). */
export function monthlyCredits(
  f: Pick<GlobalSearchFields, 'queries' | 'pages_per_query' | 'every_hours'>,
) {
  const perRun = f.queries.filter((q) => q.trim()).length * (f.pages_per_query ?? 1)
  return Math.ceil(perRun * ((30 * 24) / (f.every_hours ?? 72)))
}

/** `poll`: while a run started here is going, so its result shows up. */
export function useGlobalSearch(poll = false) {
  return useQuery({
    queryKey: queryKeys.globalSearch,
    queryFn: () => apiFetch<GlobalSearchDetail>(BASE),
    refetchInterval: poll ? POLL_MS : false,
  })
}

function useRefresh() {
  const queryClient = useQueryClient()
  // Its openings show on the Openings page too.
  return () => queryClient.invalidateQueries({ queryKey: queryKeys.openings })
}

export function useUpdateGlobalSearch() {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: (body: GlobalSearchFields) => apiFetch<GlobalSearchDetail>(BASE, json('PUT', body)),
    onSuccess: () => void refresh(),
  })
}

/** The first search, 1 page: 1 credit, or none if it ran recently. Saves no openings. */
export function useTryGlobalSearch() {
  return useMutation({
    mutationFn: (body: GlobalSearchFields) =>
      apiFetch<TestResult>(`${BASE}/test`, json('POST', body)),
  })
}

/** Run every search now, in the background (the cache and the monthly limit still apply). */
export function useRunGlobalSearch() {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: () => apiFetch<null>(`${BASE}/check`, { method: 'POST' }),
    onSuccess: () => void refresh(),
  })
}
