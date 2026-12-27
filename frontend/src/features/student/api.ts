import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { apiFetch } from '@/lib/api/client'
import { queryKeys } from '@/lib/api/query-keys'
import type { components } from '@/lib/api/schema'

/** A student's own flow (docs/adr/0018): follow companies → feed → add a job → match, prep,
 * practice → readiness, gaps and the tracker. Students on their own plan only. */
export type Follows = components['schemas']['Follows']
export type Feed = components['schemas']['Feed']
export type FeedOpening = components['schemas']['FeedOpening']
export type TrackedJob = components['schemas']['TrackedJob']
export type TrackedJobs = components['schemas']['TrackedJobs']
export type TrackedJobDetail = components['schemas']['TrackedJobDetail']
export type OpenSearchResult = components['schemas']['OpenSearchResult']
export type Gaps = components['schemas']['Gaps']
export type TrackerStatus = NonNullable<TrackedJob['tracker_status']>

const POLL_MS = 3000
const JSON_HEADERS = { 'Content-Type': 'application/json' }
const busy = (j: { job_status: string; match: { status: string } | null }) =>
  j.job_status === 'pending' ||
  j.job_status === 'parsing' ||
  j.match?.status === 'queued' ||
  j.match?.status === 'scoring'

export const trackedBase = (jobId: string) => `/me/tracked/${encodeURIComponent(jobId)}`

export function useFollows(enabled = true) {
  return useQuery({
    queryKey: queryKeys.myFollows,
    queryFn: () => apiFetch<Follows>('/me/follows'),
    enabled,
  })
}

export function useSetFollows() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (keys: string[]) =>
      apiFetch<Follows>('/me/follows', {
        method: 'PUT',
        headers: JSON_HEADERS,
        body: JSON.stringify({ company_keys: keys }),
      }),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.myFollows, data)
      void queryClient.invalidateQueries({ queryKey: ['me', 'feed'] })
    },
  })
}

export type FeedSort = 'new' | 'fit'
export type FeedParams = {
  track?: string
  q?: string
  family?: string
  city?: string
  seniority?: string
  sort?: FeedSort
}

export function useFeed(params: FeedParams, enabled = true) {
  const search = new URLSearchParams()
  for (const key of ['track', 'q', 'family', 'city', 'seniority', 'sort'] as const) {
    const value = params[key]
    if (value) search.set(key, value)
  }
  const qs = search.toString()
  return useQuery({
    queryKey: queryKeys.myFeed(qs),
    queryFn: () => apiFetch<Feed>(`/me/feed${qs ? `?${qs}` : ''}`),
    enabled,
  })
}

export function useOpenSearch() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (query: string) =>
      apiFetch<OpenSearchResult>('/me/open-search', {
        method: 'POST',
        headers: JSON_HEADERS,
        body: JSON.stringify({ query }),
      }),
    onSettled: () => void queryClient.invalidateQueries({ queryKey: queryKeys.myPlan }),
  })
}

export function useTracked(enabled = true) {
  return useQuery({
    queryKey: queryKeys.myTracked,
    queryFn: () => apiFetch<TrackedJobs>('/me/tracked'),
    enabled,
    refetchInterval: (query) => (query.state.data?.jobs.some(busy) ? POLL_MS : false),
  })
}

export function useTrackedJob(jobId: string) {
  return useQuery({
    queryKey: queryKeys.myTrackedJob(jobId),
    queryFn: () => apiFetch<TrackedJobDetail>(trackedBase(jobId)),
    enabled: Boolean(jobId),
    refetchInterval: (query) => (query.state.data && busy(query.state.data) ? POLL_MS : false),
  })
}

function useTrackedChange<V>(fn: (v: V) => Promise<TrackedJobDetail>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: (job) => queryClient.setQueryData(queryKeys.myTrackedJob(job.job_id), job),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.myTracked })
      void queryClient.invalidateQueries({ queryKey: queryKeys.myPlan })
      void queryClient.invalidateQueries({ queryKey: ['me', 'feed'] })
    },
  })
}

/** Add several openings, one after another (each counts one job). Stops at the first
 * refusal (e.g. this month's jobs are used) and reports it with how many were added. */
export function useAddJobs() {
  const queryClient = useQueryClient()
  const [done, setDone] = useState(0)
  const mutation = useMutation({
    mutationFn: async (openingIds: string[]) => {
      setDone(0)
      for (const [i, id] of openingIds.entries()) {
        await apiFetch<TrackedJobDetail>('/me/tracked', {
          method: 'POST',
          headers: JSON_HEADERS,
          body: JSON.stringify({ opening_id: id }),
        })
        setDone(i + 1)
      }
      return openingIds.length
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.myTracked })
      void queryClient.invalidateQueries({ queryKey: queryKeys.myPlan })
      void queryClient.invalidateQueries({ queryKey: ['me', 'feed'] })
    },
  })
  return { ...mutation, done }
}

/** Add an opening (feed or Open Search) or a pasted JD to My jobs. */
export function useAddJob() {
  return useTrackedChange(
    (body: { opening_id?: string; title?: string; company?: string; description?: string }) =>
      apiFetch<TrackedJobDetail>('/me/tracked', {
        method: 'POST',
        headers: JSON_HEADERS,
        body: JSON.stringify(body),
      }),
  )
}

export function useRecheck(jobId: string) {
  return useTrackedChange((resumeId: string | null) =>
    apiFetch<TrackedJobDetail>(`${trackedBase(jobId)}/recheck`, {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify({ resume_id: resumeId }),
    }),
  )
}

export function useSetTracker(jobId: string) {
  return useTrackedChange((status: TrackerStatus | null) =>
    apiFetch<TrackedJobDetail>(`${trackedBase(jobId)}/tracker`, {
      method: 'PUT',
      headers: JSON_HEADERS,
      body: JSON.stringify({ status }),
    }),
  )
}

export function useRemoveJob() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (jobId: string) => apiFetch<null>(trackedBase(jobId), { method: 'DELETE' }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: queryKeys.myTracked }),
  })
}

export function useGaps(enabled = true) {
  return useQuery({
    queryKey: queryKeys.myGaps,
    queryFn: () => apiFetch<Gaps>('/me/gaps'),
    enabled,
  })
}

export const TRACKER_LABEL: Record<TrackerStatus, string> = {
  saved: 'Saved',
  applied: 'Applied',
  interview: 'Interview',
  offer: 'Offer',
  rejected: 'Not selected',
}

export const READINESS_LABEL = { ready: 'Ready', almost: 'Almost', not_yet: 'Not yet' } as const
export const FIT_LABEL = {
  many: 'Many of your skills',
  some: 'Some of your skills',
  few: 'Few of your skills',
} as const
