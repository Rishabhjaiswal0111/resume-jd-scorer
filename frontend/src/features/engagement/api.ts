import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api/client'
import { queryKeys } from '@/lib/api/query-keys'
import type { components } from '@/lib/api/schema'

export type CandidateEngagement = components['schemas']['CandidateEngagement']
export type JobEngagement = components['schemas']['JobEngagement']
export type InviteView = components['schemas']['InviteView']
export type SectionTime = components['schemas']['SectionTime']
export type VisitView = components['schemas']['VisitView']
export type TimelineEvent = components['schemas']['TimelineEvent']

// Activity arrives while the candidate is on the page: keep the view reasonably fresh.
const REFRESH_MS = 30_000

export function useCandidateEngagement(jobId: string, jobCandidateId: string) {
  return useQuery({
    queryKey: queryKeys.candidateEngagement(jobId, jobCandidateId),
    queryFn: () =>
      apiFetch<CandidateEngagement>(`/jobs/${jobId}/candidates/${jobCandidateId}/engagement`),
    enabled: Boolean(jobId && jobCandidateId),
    refetchInterval: REFRESH_MS,
  })
}

export function useJobEngagement(jobId: string) {
  return useQuery({
    queryKey: queryKeys.jobEngagement(jobId),
    queryFn: () => apiFetch<JobEngagement>(`/jobs/${jobId}/engagement`),
    enabled: Boolean(jobId),
    refetchInterval: REFRESH_MS,
  })
}

function useRefreshAfter(jobId: string, jobCandidateId: string) {
  const queryClient = useQueryClient()
  return () => {
    void queryClient.invalidateQueries({
      queryKey: queryKeys.candidateEngagement(jobId, jobCandidateId),
    })
    void queryClient.invalidateQueries({ queryKey: queryKeys.jobCandidates(jobId) })
    void queryClient.invalidateQueries({ queryKey: queryKeys.jobEngagement(jobId) })
  }
}

/** A new link; its token is in this response only. */
export function useCreateInvite(jobId: string, jobCandidateId: string) {
  const refresh = useRefreshAfter(jobId, jobCandidateId)
  return useMutation({
    mutationFn: () =>
      apiFetch<InviteView>(`/jobs/${jobId}/candidates/${jobCandidateId}/invite`, {
        method: 'POST',
      }),
    onSuccess: refresh,
  })
}

export function useRevokeInvite(jobId: string, jobCandidateId: string) {
  const refresh = useRefreshAfter(jobId, jobCandidateId)
  return useMutation({
    mutationFn: () =>
      apiFetch<null>(`/jobs/${jobId}/candidates/${jobCandidateId}/invite`, { method: 'DELETE' }),
    onSuccess: refresh,
  })
}

export const portalUrl = (token: string) => `${window.location.origin}/prep/${token}`
