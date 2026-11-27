import { useMutation, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'

import { API_BASE, apiFetch, isNotFound } from '@/lib/api/client'
import { queryKeys } from '@/lib/api/query-keys'
import type { components } from '@/lib/api/schema'

import { Tracker, type Report } from './tracker'

export type PortalView = components['schemas']['PortalView']

/**
 * Where a candidate's prep lives in the API: `/portal/{token}` (the link the recruiter
 * sent) or `/me/jobs/{openingId}/prep` (their own account). Both answer the same view
 * and take the same `/events` and `/report` posts.
 */
export const linkPortal = (token: string) => `/portal/${encodeURIComponent(token)}`
export const accountPortal = (openingId: string) => `/me/jobs/${encodeURIComponent(openingId)}/prep`

export function usePortal(base: string, enabled = true) {
  return useQuery({
    queryKey: queryKeys.portal(base),
    queryFn: () => apiFetch<PortalView>(base),
    enabled: enabled && Boolean(base),
    retry: (count, error) => !isNotFound(error) && count < 2,
    // Coming back from an article must not reload the page's material.
    refetchOnWindowFocus: false,
  })
}

async function sendReport(base: string, report: Report, beacon: boolean): Promise<boolean> {
  const body = JSON.stringify(report)
  if (beacon && typeof navigator.sendBeacon === 'function')
    return navigator.sendBeacon(
      `${API_BASE}${base}/events`,
      new Blob([body], { type: 'application/json' }),
    )
  try {
    await apiFetch<null>(`${base}/events`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
      keepalive: true,
    })
    return true
  } catch {
    return false
  }
}

/** One tracker per page load, recording while `enabled` (the pack loaded). */
export function useTracker(base: string, enabled: boolean): Tracker {
  const [tracker] = useState(
    () => new Tracker((report, beacon) => sendReport(base, report, beacon)),
  )
  useEffect(() => {
    if (!enabled) return
    tracker.start()
    return () => tracker.stop()
  }, [enabled, tracker])
  return tracker
}

export type ReportReason = components['schemas']['ItemFlag']['reason']

/** The candidate flags a video / article; the recruiter reviews it. */
export function useReportItem(base: string) {
  return useMutation({
    mutationFn: (body: { item_id: string; reason: ReportReason }) =>
      apiFetch<null>(`${base}/report`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
  })
}
