import { useLocation } from 'react-router'

/**
 * Where a page was opened from, carried in the link's `state`, so its back link can
 * return there (search results, a job, ...) instead of a fixed parent page.
 */
export type From = {
  /** Path + query of the page the link was clicked on. */
  path: string
  /** What the back link says, e.g. "Search results" or the job title. */
  label: string
  /** That page's position in the browser history (react-router keeps it in history.state). */
  idx?: number
}

export type NavState = { from?: From }

/** react-router stores the entry's position in `history.state.idx` (browser router only). */
export function historyIdx(): number | undefined {
  const state: unknown = typeof window === 'undefined' ? null : window.history.state
  if (state && typeof state === 'object' && 'idx' in state && typeof state.idx === 'number')
    return state.idx
  return undefined
}

export function readFrom(state: unknown): From | undefined {
  if (!state || typeof state !== 'object' || !('from' in state)) return undefined
  const from = (state as NavState).from
  return from && typeof from.path === 'string' && typeof from.label === 'string' ? from : undefined
}

/**
 * Link state that says "opened from this page". Pass it to `<Link state={...}>` on links
 * whose target page has a `BackLink`.
 */
export function useFromHere(label: string): NavState {
  const location = useLocation()
  return { from: { path: location.pathname + location.search, label, idx: historyIdx() } }
}
