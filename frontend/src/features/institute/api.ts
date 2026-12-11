import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api/client'
import { queryKeys } from '@/lib/api/query-keys'
import type { components } from '@/lib/api/schema'

/** An institute's own settings: plan and usage, students, team, code, cap (docs/adr/0018). */
export type InstituteOverview = components['schemas']['InstituteOverview']
export type StaffMember = components['schemas']['StaffMember']

const JSON_HEADERS = { 'Content-Type': 'application/json' }

export function useInstitute(enabled = true) {
  return useQuery({
    queryKey: queryKeys.institute,
    queryFn: () => apiFetch<InstituteOverview>('/institute'),
    enabled,
    staleTime: 30_000,
  })
}

function useInstituteChange<V>(fn: (v: V) => Promise<unknown>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: queryKeys.institute }),
  })
}

export function useNewCode() {
  return useInstituteChange(() =>
    apiFetch<InstituteOverview>('/institute/code', { method: 'POST' }),
  )
}

export function useStudentCap() {
  return useInstituteChange((cap: number | null) =>
    apiFetch<InstituteOverview>('/institute/student-cap', {
      method: 'PUT',
      headers: JSON_HEADERS,
      body: JSON.stringify({ per_student_cap: cap }),
    }),
  )
}

export function useAddStaff() {
  return useInstituteChange(
    (body: { email: string; name: string; password: string; role: string }) =>
      apiFetch<StaffMember>('/institute/staff', {
        method: 'POST',
        headers: JSON_HEADERS,
        body: JSON.stringify(body),
      }),
  )
}
