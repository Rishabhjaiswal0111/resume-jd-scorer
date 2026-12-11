import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api/client'
import { queryKeys } from '@/lib/api/query-keys'
import type { components } from '@/lib/api/schema'

export type MyJobs = components['schemas']['MyJobs']
export type MyJob = components['schemas']['MyJob']
export type MyJobDetail = components['schemas']['MyJobDetail']
export type MatchBrief = components['schemas']['MatchBrief']
export type MatchView = components['schemas']['MatchView']
export type MyResume = components['schemas']['MyResume']
export type MyProfile = components['schemas']['MyProfile']

const POLL_MS = 3000

export const isChecking = (match: { status: string } | null | undefined) =>
  match?.status === 'queued' || match?.status === 'scoring'

/** The jobs the hiring team published, with my match where I checked it. */
export function useMyJobs() {
  return useQuery({
    queryKey: queryKeys.myJobs,
    queryFn: () => apiFetch<MyJobs>('/me/jobs'),
    refetchInterval: (query) =>
      query.state.data?.jobs.some((j) => isChecking(j.match)) ? POLL_MS : false,
  })
}

export function useMyJob(openingId: string) {
  return useQuery({
    queryKey: queryKeys.myJob(openingId),
    queryFn: () => apiFetch<MyJobDetail>(`/me/jobs/${openingId}`),
    enabled: Boolean(openingId),
    refetchInterval: (query) => (isChecking(query.state.data?.match) ? POLL_MS : false),
  })
}

export function useMyResumes() {
  return useQuery({
    queryKey: queryKeys.myResumes,
    queryFn: () => apiFetch<MyResume[]>('/me/resumes'),
  })
}

/** Add a resume to my library (the first one, or `makeDefault`, becomes the default). */
export function useAddResume() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ file, makeDefault }: { file: File; makeDefault: boolean }) => {
      const body = new FormData()
      body.append('resume', file)
      body.append('make_default', String(makeDefault))
      return apiFetch<MyResume>('/me/resumes', { method: 'POST', body })
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.myResumes })
      void queryClient.invalidateQueries({ queryKey: queryKeys.myJobs, exact: true })
    },
  })
}

export function useSetDefaultResume() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (resumeId: string) =>
      apiFetch<MyResume[]>(`/me/resumes/${resumeId}/default`, { method: 'POST' }),
    onSuccess: (list) => queryClient.setQueryData(queryKeys.myResumes, list),
  })
}

export function useMyProfile() {
  return useQuery({
    queryKey: queryKeys.myProfile,
    queryFn: () => apiFetch<MyProfile>('/me/profile'),
  })
}

export function useUpdateProfile() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: { name?: string; program_id?: string | null }) =>
      apiFetch<MyProfile>('/me/profile', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    onSuccess: (profile) => {
      queryClient.setQueryData(queryKeys.myProfile, profile)
      void queryClient.invalidateQueries({ queryKey: queryKeys.me })
    },
  })
}

/** Score one of my resumes (default unless `resumeId`) against the job, in the
 *  background; the job page polls. */
export function useCheckMatch(openingId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (resumeId?: string | null) =>
      apiFetch<MyJobDetail>(`/me/jobs/${openingId}/match`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ resume_id: resumeId ?? null }),
      }),
    onSuccess: (detail) => {
      queryClient.setQueryData(queryKeys.myJob(openingId), detail)
      void queryClient.invalidateQueries({ queryKey: queryKeys.myJobs, exact: true })
      void queryClient.invalidateQueries({ queryKey: queryKeys.myResumes })
    },
  })
}

export function useSignup() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: {
      name: string
      email: string
      password: string
      program_id?: string | null
      invite_code?: string | null
      college?: string | null
      referral_code?: string | null
    }) =>
      apiFetch<components['schemas']['UserView']>('/auth/signup', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    onSuccess: (user) => {
      queryClient.clear()
      queryClient.setQueryData(queryKeys.me, user)
    },
  })
}
