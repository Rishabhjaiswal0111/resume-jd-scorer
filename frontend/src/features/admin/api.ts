import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api/client'
import { queryKeys } from '@/lib/api/query-keys'
import type { components } from '@/lib/api/schema'

/** The platform admin console (docs/adr/0018 §10). */
export type ClientList = components['schemas']['ClientList']
export type ClientRow = components['schemas']['ClientRow']
export type ClientDetail = components['schemas']['ClientDetail']
export type ActionInput = components['schemas']['ActionInput']
export type PlanRow = components['schemas']['PlanRow']
export type ControlRow = components['schemas']['ControlRow']
export type AdminAnalytics = components['schemas']['AdminAnalytics']
export type HistoryRow = components['schemas']['HistoryRow']
export type NewInstitute = components['schemas']['NewInstitute']
export type NewPlanVersion = components['schemas']['NewPlanVersion']
export type OpsPerson = components['schemas']['OpsPerson']
export type OpsDaily = components['schemas']['OpsDaily']
export type OpsDay = components['schemas']['OpsDay']
export type OpsTrialInput = components['schemas']['OpsTrialInput']

const JSON_HEADERS = { 'Content-Type': 'application/json' }
const post = (body: unknown, method = 'POST') => ({
  method,
  headers: JSON_HEADERS,
  body: JSON.stringify(body),
})

export function useClients(params: Record<string, string | boolean | undefined>) {
  const search = new URLSearchParams()
  for (const [k, v] of Object.entries(params))
    if (v !== undefined && v !== '') search.set(k, String(v))
  const qs = search.toString()
  return useQuery({
    queryKey: queryKeys.adminClients(qs),
    queryFn: () => apiFetch<ClientList>(`/admin/clients${qs ? `?${qs}` : ''}`),
  })
}

export function useClient(kind: string, id: string) {
  return useQuery({
    queryKey: queryKeys.adminClient(kind, id),
    queryFn: () => apiFetch<ClientDetail>(`/admin/clients/${kind}/${id}`),
    enabled: Boolean(kind && id),
  })
}

export function useClientAction(kind: string, id: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: ActionInput) =>
      apiFetch<ClientDetail>(`/admin/clients/${kind}/${id}/actions`, post(body)),
    onSuccess: (detail) => {
      queryClient.setQueryData(queryKeys.adminClient(kind, id), detail)
      void queryClient.invalidateQueries({ queryKey: ['admin', 'clients'] })
    },
  })
}

export function useNewInstitute() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: NewInstitute) => apiFetch<ClientDetail>('/admin/institutes', post(body)),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: queryKeys.admin }),
  })
}

export function usePlans() {
  return useQuery({
    queryKey: queryKeys.adminPlans,
    queryFn: () => apiFetch<PlanRow[]>('/admin/plans'),
  })
}

export function useNewPlanVersion() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: NewPlanVersion) => apiFetch<PlanRow>('/admin/plans', post(body)),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: queryKeys.adminPlans }),
  })
}

export function useMovePlan() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ planId, ...body }: { planId: string; to_version: number; reason: string }) =>
      apiFetch<{ moved: number }>(`/admin/plans/${planId}/move`, post(body)),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: queryKeys.admin }),
  })
}

export function useControls() {
  return useQuery({
    queryKey: queryKeys.adminControls,
    queryFn: () => apiFetch<ControlRow[]>('/admin/controls'),
  })
}

export function useSetControl() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ key, ...body }: { key: string; on: boolean; reason: string }) =>
      apiFetch<ControlRow[]>(`/admin/controls/${key}`, post(body, 'PUT')),
    onSuccess: (rows) => queryClient.setQueryData(queryKeys.adminControls, rows),
  })
}

export function useAdminAnalytics() {
  return useQuery({
    queryKey: queryKeys.adminAnalytics,
    queryFn: () => apiFetch<AdminAnalytics>('/admin/analytics'),
  })
}

export function useAdminHistory() {
  return useQuery({
    queryKey: queryKeys.adminHistory,
    queryFn: () => apiFetch<HistoryRow[]>('/admin/history'),
  })
}

/** The ops tab (docs/adr/0020): anyone by email, trials for any email, daily numbers. */
export function useOpsPerson(email: string) {
  return useQuery({
    queryKey: queryKeys.opsPerson(email),
    // A POST: the email stays out of URLs and access logs.
    queryFn: () => apiFetch<OpsPerson>('/admin/ops/person', post({ email })),
    enabled: email.includes('@'),
  })
}

export function useOpsTrial() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: OpsTrialInput) => apiFetch<OpsPerson>('/admin/ops/trial', post(body)),
    onSuccess: (person) => {
      queryClient.setQueryData(queryKeys.opsPerson(person.email), person)
      void queryClient.invalidateQueries({ queryKey: ['admin', 'ops', 'daily'] })
      void queryClient.invalidateQueries({ queryKey: ['admin', 'clients'] })
      void queryClient.invalidateQueries({ queryKey: ['admin', 'client'] })
    },
  })
}

export function useOpsDaily(days = 14) {
  return useQuery({
    queryKey: queryKeys.opsDaily(days),
    queryFn: () => apiFetch<OpsDaily>(`/admin/ops/daily?days=${days}`),
  })
}

export const CONTROL_LABEL: Record<string, string> = {
  pause_signups: 'Pause new sign-ups',
  pause_trials: 'Pause trials',
  pause_scoring: 'Pause matching',
  pause_open_search: 'Pause Open Search',
  pause_prep: 'Pause prep gathering',
}

/** ₹ from paise, whole rupees. */
export const rupees = (paise: number) => `₹${Math.round(paise / 100).toLocaleString('en-IN')}`

const ACTION_LABEL: Record<string, string> = {
  'client.set_student_cap': 'Set checks per student',
  'trial_offer.start': 'Trial offer made',
  'trial_offer.extend': 'Trial offer extended',
  'trial_offer.end': 'Trial offer stopped',
}

/** "client.extend_trial" → "Extend trial"; "plan.move_clients" → "Plan: move clients". */
export function actionLabel(action: string): string {
  if (ACTION_LABEL[action]) return ACTION_LABEL[action]
  const [scope = '', what = ''] = action.includes('.') ? action.split('.', 2) : ['', action]
  const words = what.replaceAll('_', ' ')
  if (!scope || scope === 'client') return words.charAt(0).toUpperCase() + words.slice(1)
  const area = scope.replaceAll('_', ' ')
  return `${area.charAt(0).toUpperCase()}${area.slice(1)}: ${words}`
}

/** Account roles in plain words (console only). */
export const ROLE_LABEL: Record<string, string> = {
  candidate: 'student',
  org_admin: 'institute admin',
  recruiter: 'team',
  admin: 'platform admin',
}

/** "student_standard" → "Standard". */
export const planLabel = (code: string) => {
  const name = code.replace(/^(student|institute)_/, '')
  return name.charAt(0).toUpperCase() + name.slice(1)
}
