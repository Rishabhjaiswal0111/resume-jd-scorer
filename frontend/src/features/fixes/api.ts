import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api/client'
import type { components } from '@/lib/api/schema'

/** Resume fixes for one match (docs/adr/0019). `base` is the job's API path: a published
 * job's (`/me/jobs/{openingId}`) or one the student added (`/me/tracked/{jobId}`). */
export type ResumeFixesView = components['schemas']['ResumeFixesView']
export type ResumeFix = components['schemas']['ResumeFix']

const POLL_MS = 3000
const key = (base: string) => ['me', 'fixes', base] as const
export const isWritingFixes = (status: string | undefined) =>
  status === 'queued' || status === 'generating'

export function useFixes(base: string, enabled: boolean) {
  return useQuery({
    queryKey: key(base),
    queryFn: () => apiFetch<ResumeFixesView>(`${base}/fixes`),
    enabled,
    retry: false,
    refetchInterval: (query) => (isWritingFixes(query.state.data?.status) ? POLL_MS : false),
  })
}

export function useRequestFixes(base: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiFetch<ResumeFixesView>(`${base}/fixes`, { method: 'POST' }),
    onSuccess: (view) => queryClient.setQueryData(key(base), view),
  })
}
