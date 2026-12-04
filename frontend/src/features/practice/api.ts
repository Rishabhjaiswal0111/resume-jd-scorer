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

/** My practice questions for a job, ordered by my match (docs/adr/0016). */
export function usePractice(openingId: string, enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.myPractice(openingId),
    queryFn: () => apiFetch<PracticeView>(`/me/jobs/${openingId}/practice`),
    enabled: enabled && Boolean(openingId),
    retry: false,
    refetchInterval: (query) => (isWriting(query.state.data?.status) ? POLL_MS : false),
  })
}

/** Tick a question practised and/or keep notes on it; the answer is the whole view. */
export function useSavePractice(openingId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ key, body }: { key: string; body: PracticeUpdate }) =>
      apiFetch<PracticeView>(`/me/jobs/${openingId}/practice/${encodeURIComponent(key)}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    onSuccess: (view) => queryClient.setQueryData(queryKeys.myPractice(openingId), view),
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
