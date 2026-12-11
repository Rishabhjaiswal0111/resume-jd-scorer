import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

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

export function useFeed(params: { track?: string; q?: string }, enabled = true) {
  const search = new URLSearchParams()
  if (params.track) search.set('track', params.track)
  if (params.q) search.set('q', params.q)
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
