import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api/client'
import { queryKeys } from '@/lib/api/query-keys'
import type { components } from '@/lib/api/schema'

/** The programmes candidates belong to (docs/adr/0015): shared by sign-up, the
 * candidate's profile and the team's analytics, so it lives outside the features. */
export type Program = components['schemas']['ProgramItem']

export function usePrograms() {
  return useQuery({
    queryKey: queryKeys.programs,
    queryFn: () => apiFetch<Program[]>('/programs'),
    staleTime: 60_000,
  })
}

export type InstituteLookup = components['schemas']['InstituteLookup']

/** Sign-up: the institute's name and programmes for the code the student typed. */
export function useInstituteByCode(code: string) {
  const clean = code.replace(/\s+/g, '').toUpperCase()
  const lookup = useQuery({
    queryKey: queryKeys.instituteLookup(clean),
    queryFn: () =>
      apiFetch<InstituteLookup>(`/programs/institute?code=${encodeURIComponent(clean)}`),
    enabled: clean.length >= 6,
    staleTime: 60_000,
  })
  const programs = useQuery({
    queryKey: queryKeys.institutePrograms(clean),
    queryFn: () => apiFetch<Program[]>(`/programs?code=${encodeURIComponent(clean)}`),
    enabled: Boolean(lookup.data?.found),
    staleTime: 60_000,
  })
  return { lookup, programs }
}

function useProgramChange<V>(fn: (v: V) => Promise<unknown>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.programs })
      void queryClient.invalidateQueries({ queryKey: queryKeys.analytics })
    },
  })
}

const JSON_HEADERS = { 'Content-Type': 'application/json' }

export function useAddProgram() {
  return useProgramChange((name: string) =>
    apiFetch<Program>('/programs', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify({ name }),
    }),
  )
}

export function useRenameProgram() {
  return useProgramChange(({ id, name }: { id: string; name: string }) =>
    apiFetch<Program>(`/programs/${id}`, {
      method: 'PATCH',
      headers: JSON_HEADERS,
      body: JSON.stringify({ name }),
    }),
  )
}

export function useDeleteProgram() {
  return useProgramChange((id: string) => apiFetch<void>(`/programs/${id}`, { method: 'DELETE' }))
}
