import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api/client'
import { queryKeys } from '@/lib/api/query-keys'
import type { components } from '@/lib/api/schema'

export type PrepPack = components['schemas']['PrepPack']
export type PrepItem = components['schemas']['PrepItem']
export type PrepTopic = components['schemas']['PrepTopic']
export type CompanyProfile = components['schemas']['CompanyProfileView']
export type CompanyFigure = components['schemas']['CompanyFigure']
export type ItemReport = components['schemas']['ItemReport']
export type PrepReview = components['schemas']['PrepReview']
export type BlockedItem = components['schemas']['BlockedItem']
export type PrepSection = PrepPack['hidden_sections'][number]
type JobDetail = components['schemas']['JobDetail']
/** What the material views need: the recruiter's PrepPack and the candidate portal's
 *  pack both have it (the portal's has no recruiter-only fields). */
export type PackContent = Pick<
  PrepPack,
  'company' | 'company_profile' | 'company_updates' | 'role_videos' | 'topics'
> & { company_profile_hidden?: boolean }

const POLL_MS = 2500

export const isPrepBusy = (pack: Pick<PrepPack, 'status'>) =>
  pack.status === 'queued' || pack.status === 'fetching'

export function hasContent(pack: PackContent): boolean {
  return (
    pack.company_profile != null ||
    pack.company_updates.length > 0 ||
    pack.role_videos.length > 0 ||
    pack.topics.some((t) => t.videos.length > 0 || t.news.length > 0)
  )
}

export function usePrepPack(jobId: string, enabled = true) {
  return useQuery({
    queryKey: queryKeys.jobPrep(jobId),
    queryFn: () => apiFetch<PrepPack>(`/jobs/${jobId}/prep`),
    enabled: enabled && Boolean(jobId),
    refetchInterval: (query) =>
      query.state.data && isPrepBusy(query.state.data) ? POLL_MS : false,
  })
}

export function useRefreshPrep(jobId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiFetch<PrepPack>(`/jobs/${jobId}/prep/refresh`, { method: 'POST' }),
    onSuccess: (pack) => queryClient.setQueryData(queryKeys.jobPrep(jobId), pack),
  })
}

export function useUpdateCompany(jobId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: {
      company?: string
      company_profile_hidden?: boolean
      prep_review_required?: boolean
      prep_shown?: boolean
      prep_hidden_sections?: PrepSection[]
    }) =>
      apiFetch<JobDetail>(`/jobs/${jobId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    onSuccess: (job) => {
      queryClient.setQueryData(queryKeys.job(jobId), job)
      void queryClient.invalidateQueries({ queryKey: queryKeys.jobPrep(jobId) })
      // Show nothing / the practice switch change what candidates see of practice too.
      void queryClient.invalidateQueries({ queryKey: queryKeys.jobPractice(jobId) })
    },
  })
}

/** A pack-changing action (approve, hide, unhide): the answer is the updated pack. */
function usePackAction<T>(jobId: string, request: (arg: T) => Promise<PrepPack>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: request,
    onSuccess: (pack) => queryClient.setQueryData(queryKeys.jobPrep(jobId), pack),
  })
}

/** Candidates see the material shown now. */
export function useApprovePrep(jobId: string) {
  return usePackAction(jobId, () =>
    apiFetch<PrepPack>(`/jobs/${jobId}/prep/approve`, { method: 'POST' }),
  )
}

/** Remove a video / article for every candidate on the job (also after refresh). */
export function useHideItem(jobId: string) {
  return usePackAction(jobId, (url: string) =>
    apiFetch<PrepPack>(`/jobs/${jobId}/prep/hidden`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url }),
    }),
  )
}

export function useUnhideItem(jobId: string) {
  return usePackAction(jobId, (url: string) =>
    apiFetch<PrepPack>(`/jobs/${jobId}/prep/hidden?${new URLSearchParams({ url })}`, {
      method: 'DELETE',
    }),
  )
}

const BLOCKED_KEY = ['prep', 'blocked'] as const

/** Block a video / article for good: no job's pack shows it again, for any account. */
export function useBlockItem(jobId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (url: string) =>
      apiFetch<PrepPack>(`/jobs/${jobId}/prep/blocked`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url }),
      }),
    onSuccess: (pack) => {
      queryClient.setQueryData(queryKeys.jobPrep(jobId), pack)
      void queryClient.invalidateQueries({ queryKey: BLOCKED_KEY })
    },
  })
}

/** Every blocked link (shared by the whole team). */
export function useBlocked(enabled = true) {
  return useQuery({
    queryKey: BLOCKED_KEY,
    queryFn: () => apiFetch<BlockedItem[]>('/prep/blocked'),
    enabled,
  })
}

export function useUnblock() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (url: string) =>
      apiFetch<null>(`/prep/blocked?${new URLSearchParams({ url })}`, { method: 'DELETE' }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: BLOCKED_KEY })
      void queryClient.invalidateQueries({ queryKey: queryKeys.jobs })
    },
  })
}
