import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api/client'
import { queryKeys } from '@/lib/api/query-keys'
import type { components } from '@/lib/api/schema'

export type PracticeView = components['schemas']['PracticeView']
export type PracticeQuestion = components['schemas']['PracticeQuestion']
export type PracticeUpdate = components['schemas']['PracticeUpdate']
export type TeamPractice = components['schemas']['TeamPractice']

const POLL_MS = 3000

/** The questions are still being written (one model call per job). */
export const isWriting = (status: string | undefined) =>
  status === 'queued' || status === 'generating'

/** The practice API path of a published job (by opening id). A job the student added
 * uses `/me/tracked/{jobId}` instead. */
export const publishedBase = (openingId: string) => `/me/jobs/${encodeURIComponent(openingId)}`

/** My practice questions for a job, ordered by my match (docs/adr/0016). `base` is the
 * job's API path: `publishedBase(openingId)` or `/me/tracked/{jobId}`. */
export function usePractice(base: string, enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.myPractice(base),
    queryFn: () => apiFetch<PracticeView>(`${base}/practice`),
    enabled: enabled && Boolean(base),
    retry: false,
    refetchInterval: (query) => (isWriting(query.state.data?.status) ? POLL_MS : false),
  })
}

/** Tick a question practised and/or keep notes on it; the answer is the whole view. */
export function useSavePractice(base: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ key, body }: { key: string; body: PracticeUpdate }) =>
      apiFetch<PracticeView>(`${base}/practice/${encodeURIComponent(key)}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    onSuccess: (view) => queryClient.setQueryData(queryKeys.myPractice(base), view),
  })
}

/** What this job's candidates practise (team; questions only, never their notes). */
export function useTeamPractice(jobId: string, enabled = true) {
  return useQuery({
    queryKey: queryKeys.jobPractice(jobId),
    queryFn: () => apiFetch<TeamPractice>(`/jobs/${jobId}/practice`),
    enabled: enabled && Boolean(jobId),
    refetchInterval: (query) => (isWriting(query.state.data?.status) ? POLL_MS : false),
  })
}

/** Write a failed question set again (team). */
export function useRetryPractice(jobId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiFetch<TeamPractice>(`/jobs/${jobId}/practice/retry`, { method: 'POST' }),
    onSuccess: (view) => queryClient.setQueryData(queryKeys.jobPractice(jobId), view),
  })
}
