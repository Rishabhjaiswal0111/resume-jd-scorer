import { useQuery } from '@tanstack/react-query'

import { ApiError, apiFetch } from '@/lib/api/client'
import { queryKeys } from '@/lib/api/query-keys'
import type { components } from '@/lib/api/schema'

export type MyPlan = components['schemas']['MyPlan']
export type MeterView = components['schemas']['MeterView']

/** My plan: what's included, what's left this month (docs/adr/0018). */
export function useMyPlan(enabled = true) {
  return useQuery({
    queryKey: queryKeys.myPlan,
    queryFn: () => apiFetch<MyPlan>('/me/plan'),
    enabled,
    staleTime: 30_000,
  })
}

export const METER_LABEL: Record<string, string> = {
  job_added: 'Jobs added',
  open_search: 'Open Search searches',
  match_check: 'Match checks',
  publish: 'Jobs published',
  recheck: 'Re-checks',
}

/** The codes a plan's limits answer with; the message from the API is already plain. */
export const PLAN_CODES = [
  'LIMIT_REACHED',
  'FEATURE_NOT_IN_PLAN',
  'PLAN_INACTIVE',
  'PAUSED',
  'EMAIL_NOT_VERIFIED',
] as const

export function planProblem(error: unknown): ApiError | null {
  return error instanceof ApiError && (PLAN_CODES as readonly string[]).includes(error.code)
    ? error
    : null
}

export const meterOf = (plan: MyPlan | undefined, meter: string) =>
  plan?.meters.find((m) => m.meter === meter)
