import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError, apiFetch } from '@/lib/api/client'
import { queryKeys } from '@/lib/api/query-keys'
import type { components } from '@/lib/api/schema'

export type User = components['schemas']['UserView']
export type DemoInfo = components['schemas']['DemoInfo']

/** The hiring team (platform admin, institute admin or recruiter), as opposed to a
 * candidate's own account. */
export const isStaff = (user: Pick<User, 'role'>) =>
  user.role === 'admin' || user.role === 'org_admin' || user.role === 'recruiter'
/** The platform admin (us): the /admin console and the shared openings list. */
export const isAdmin = (user: Pick<User, 'role'> | null | undefined) => user?.role === 'admin'

/** Where an account starts: a platform admin outside any institute starts in the console. */
export const homeFor = (user: Pick<User, 'role' | 'organization'>) =>
  user.role === 'admin' && !user.organization ? '/admin' : isStaff(user) ? '/jobs' : '/my/jobs'

/** The signed-in user; `null` when signed out (401), so callers can redirect. */
export function useMe() {
  return useQuery({
    queryKey: queryKeys.me,
    queryFn: async (): Promise<User | null> => {
      try {
        return await apiFetch<User>('/auth/me')
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null
        throw error
      }
    },
    staleTime: 5 * 60_000,
  })
}

/** Demo credentials (not offered in production). */
export function useDemoInfo() {
  return useQuery({
    queryKey: queryKeys.demo,
    queryFn: async (): Promise<DemoInfo | null> => {
      try {
        return await apiFetch<DemoInfo>('/auth/demo')
      } catch {
        return null
      }
    },
    staleTime: Infinity,
  })
}

export function useLogin() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: { email: string; password: string }) =>
      apiFetch<User>('/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    onSuccess: (user) => {
      queryClient.clear() // nothing from a previous account survives
      queryClient.setQueryData(queryKeys.me, user)
    },
  })
}

export function useLogout() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiFetch<null>('/auth/logout', { method: 'POST' }),
    onSettled: () => {
      queryClient.clear()
      queryClient.setQueryData(queryKeys.me, null)
    },
  })
}
