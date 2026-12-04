import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch, isNotFound } from '@/lib/api/client'
import { queryKeys } from '@/lib/api/query-keys'
import type { components } from '@/lib/api/schema'

export type OpeningList = components['schemas']['OpeningList']
export type OpeningItem = components['schemas']['OpeningItem']
export type OpeningDetail = components['schemas']['OpeningDetail']
export type OpeningFacets = components['schemas']['OpeningFacets']
export type FacetOption = components['schemas']['FacetOption']
export type SyncStatus = components['schemas']['SyncStatus']
export type BoardInfo = components['schemas']['BoardInfo']
export type BoardView = components['schemas']['BoardView']
export type BoardOpening = components['schemas']['BoardOpening']
export type BoardOpeningDetail = components['schemas']['BoardOpeningDetail']

/** Gathering openings takes minutes: check back every few seconds while it runs. */
const SYNC_POLL_MS = 4000

export const PAGE_SIZE = 50

export type OpeningFilters = {
  q: string
  track: string
  family: string
  sector: string
  company: string
  city: string
  seniority: string
  /** Which list: '' = company openings (careers sites + added by hand), 'global'. */
  origin: string
  mba: boolean
  published: boolean
  page: number
}

export const EMPTY_FILTERS: OpeningFilters = {
  q: '',
  track: '',
  family: '',
  sector: '',
  company: '',
  city: '',
  seniority: '',
  origin: '',
  mba: false,
  published: false,
  page: 0,
}

export function filtersToParams(f: OpeningFilters): URLSearchParams {
  const params = new URLSearchParams()
  for (const key of [
    'q',
    'track',
    'family',
    'sector',
    'company',
    'city',
    'seniority',
    'origin',
  ] as const) {
    const value = f[key].trim()
    if (value) params.set(key, value)
  }
  if (f.mba) params.set('mba', 'true')
  if (f.published) params.set('published', 'true')
  if (f.page > 0) params.set('page', String(f.page))
  return params
}

export function paramsToFilters(params: URLSearchParams): OpeningFilters {
  const page = Number(params.get('page') ?? 0)
  return {
    q: params.get('q') ?? '',
    track: params.get('track') ?? '',
    family: params.get('family') ?? '',
    sector: params.get('sector') ?? '',
    company: params.get('company') ?? '',
    city: params.get('city') ?? '',
    seniority: params.get('seniority') ?? '',
    origin: params.get('origin') ?? '',
    mba: params.get('mba') === 'true',
    published: params.get('published') === 'true',
    page: Number.isInteger(page) && page > 0 ? page : 0,
  }
}

/** The Openings page's three tabs. */
export type OpeningsView = 'companies' | 'global' | 'published'

export function viewOf(f: OpeningFilters): OpeningsView {
  if (f.published) return 'published'
  return f.origin === 'global' ? 'global' : 'companies'
}

export const isSyncing = (sync: SyncStatus | null | undefined) => sync?.status === 'running'

export function useOpenings(filters: OpeningFilters) {
  const params = filtersToParams({ ...filters, page: 0 })
  // The Published tab shows both kinds; the other two tabs one each.
  if (!filters.published) params.set('origin', filters.origin === 'global' ? 'global' : 'companies')
  params.set('limit', String(PAGE_SIZE))
  params.set('offset', String(filters.page * PAGE_SIZE))
  const query = params.toString()
  return useQuery({
    queryKey: queryKeys.openingsList(query),
    queryFn: () => apiFetch<OpeningList>(`/openings?${query}`),
    // Changing a filter keeps the current list on screen (dimmed) until the new one loads.
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (isSyncing(q.state.data?.sync) ? SYNC_POLL_MS : false),
  })
}

export function useOpening(openingId: string) {
  return useQuery({
    queryKey: queryKeys.opening(openingId),
    queryFn: () => apiFetch<OpeningDetail>(`/openings/${openingId}`),
    enabled: Boolean(openingId),
    retry: (count, error) => !isNotFound(error) && count < 2,
  })
}

export function useSyncStatus(enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.openingsSync,
    queryFn: () => apiFetch<SyncStatus | null>('/openings/sync'),
    enabled,
    refetchInterval: (q) => (isSyncing(q.state.data) ? SYNC_POLL_MS : false),
  })
}

export function useStartSync() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiFetch<SyncStatus>('/openings/sync', { method: 'POST' }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: queryKeys.openings }),
  })
}

/** Publish / archive: the row flips at once and the counts catch up after. Publishing
 * also adds it to Jobs (its JD read, prep gathered), so the jobs list refreshes too. */
export function usePublish() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (v: { openingId: string; publish: boolean }) =>
      apiFetch<{ job_id: string } | null>(`/openings/${v.openingId}/publish`, {
        method: v.publish ? 'PUT' : 'DELETE',
      }),
    onMutate: async (v) => {
      await queryClient.cancelQueries({ queryKey: queryKeys.openings })
      queryClient.setQueriesData<OpeningList>(
        { queryKey: [...queryKeys.openings, 'list'] },
        (old) =>
          old
            ? {
                ...old,
                items: old.items.map((i) =>
                  i.id === v.openingId ? { ...i, published: v.publish } : i,
                ),
              }
            : old,
      )
      queryClient.setQueryData<OpeningDetail>(queryKeys.opening(v.openingId), (old) =>
        old ? { ...old, published: v.publish } : old,
      )
    },
    // Refused (e.g. closed meanwhile) or not: the server's state replaces the guess.
    onSettled: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.openings }),
        queryClient.invalidateQueries({ queryKey: queryKeys.jobs }),
      ]),
  })
}

export function useReopenOpening(openingId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiFetch<OpeningDetail>(`/openings/${openingId}/reopen`, { method: 'POST' }),
    onSuccess: (o) => {
      queryClient.setQueryData(queryKeys.opening(openingId), o)
      void queryClient.invalidateQueries({ queryKey: queryKeys.openings })
    },
  })
}

export function useRenameBoard() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (title: string) =>
      apiFetch<BoardInfo>('/openings/board', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title }),
      }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: queryKeys.openings }),
  })
}

// ---------------------------------------------------------------- public board

export const boardPath = (token: string) => `/board/${encodeURIComponent(token)}`

export function useBoard(token: string) {
  return useQuery({
    queryKey: queryKeys.board(token),
    queryFn: () => apiFetch<BoardView>(boardPath(token)),
    enabled: Boolean(token),
    retry: (count, error) => !isNotFound(error) && count < 2,
  })
}

export function useBoardOpening(token: string, openingId: string | null) {
  return useQuery({
    queryKey: queryKeys.boardOpening(token, openingId ?? ''),
    queryFn: () => apiFetch<BoardOpeningDetail>(`${boardPath(token)}/openings/${openingId ?? ''}`),
    enabled: Boolean(token && openingId),
    staleTime: 5 * 60_000,
  })
}

// ---------------------------------------------------------------- added by hand

export type OpeningInput = components['schemas']['OpeningInput']
export type OpeningCreate = components['schemas']['OpeningCreate']

const sendJson = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

export function useAddOpening() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: OpeningCreate) =>
      apiFetch<OpeningDetail>('/openings', sendJson('POST', body)),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: queryKeys.openings }),
  })
}

export function useEditOpening(openingId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: OpeningInput) =>
      apiFetch<OpeningDetail>(`/openings/${openingId}`, sendJson('PUT', body)),
    onSuccess: (o) => {
      queryClient.setQueryData(queryKeys.opening(openingId), o)
      void queryClient.invalidateQueries({ queryKey: queryKeys.openings })
    },
  })
}

export function useCloseOpening(openingId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiFetch<OpeningDetail>(`/openings/${openingId}/close`, { method: 'POST' }),
    onSuccess: (o) => {
      queryClient.setQueryData(queryKeys.opening(openingId), o)
      void queryClient.invalidateQueries({ queryKey: queryKeys.openings })
    },
  })
}
