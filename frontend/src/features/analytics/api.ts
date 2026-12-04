import { useQuery } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api/client'
import { queryKeys } from '@/lib/api/query-keys'
import type { components } from '@/lib/api/schema'

export type TeamAnalytics = components['schemas']['TeamAnalytics']
export type ActionItem = components['schemas']['ActionItem']
export type CandidateRow = components['schemas']['CandidateRow']
export type JobRow = components['schemas']['JobRow']
export type CandidateProfile = components['schemas']['CandidateProfile']
export type ProgramRow = components['schemas']['ProgramRow']
export type JobAnalytics = components['schemas']['JobAnalytics']
export type JobApplicant = components['schemas']['JobApplicant']
export type PrepState = JobRow['prep_state']

export function useTeamAnalytics() {
  return useQuery({
    queryKey: queryKeys.analytics,
    queryFn: () => apiFetch<TeamAnalytics>('/analytics'),
  })
}

export function useCandidateProfile(userId: string) {
  return useQuery({
    queryKey: queryKeys.analyticsCandidate(userId),
    queryFn: () => apiFetch<CandidateProfile>(`/analytics/candidates/${userId}`),
    enabled: Boolean(userId),
  })
}

export function useJobAnalytics(jobId: string) {
  return useQuery({
    queryKey: queryKeys.analyticsJob(jobId),
    queryFn: () => apiFetch<JobAnalytics>(`/analytics/jobs/${jobId}`),
    enabled: Boolean(jobId),
  })
}
