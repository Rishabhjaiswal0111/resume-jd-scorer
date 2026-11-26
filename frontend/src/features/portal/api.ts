import { useMutation, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'

import { API_BASE, apiFetch, isNotFound } from '@/lib/api/client'
import { queryKeys } from '@/lib/api/query-keys'
import type { components } from '@/lib/api/schema'

import { Tracker, type Report } from './tracker'

export type PortalView = components['schemas']['PortalView']

const eventsPath = (token: string) => `/portal/${encodeURIComponent(token)}/events`

export function usePortal(token: string) {
  return useQuery({
    queryKey: queryKeys.portal(token),
    queryFn: () => apiFetch<PortalView>(`/portal/${encodeURIComponent(token)}`),
    enabled: Boolean(token),
    retry: (count, error) => !isNotFound(error) && count < 2,
    // Coming back from an article must not reload the page's material.
    refetchOnWindowFocus: false,
  })
}

async function sendReport(token: string, report: Report, beacon: boolean): Promise<boolean> {
  const body = JSON.stringify(report)
  if (beacon && typeof navigator.sendBeacon === 'function')
    return navigator.sendBeacon(
      `${API_BASE}${eventsPath(token)}`,
      new Blob([body], { type: 'application/json' }),
    )
  try {
    await apiFetch<null>(eventsPath(token), {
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

/** One tracker per page load, recording while `enabled` (the link worked). */
export function useTracker(token: string, enabled: boolean): Tracker {
  const [tracker] = useState(
    () => new Tracker((report, beacon) => sendReport(token, report, beacon)),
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
export function useReportItem(token: string) {
  return useMutation({
    mutationFn: (body: { item_id: string; reason: ReportReason }) =>
      apiFetch<null>(`/portal/${encodeURIComponent(token)}/report`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
  })
}
