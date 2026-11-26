import { ArrowLeft } from 'lucide-react'
import type { MouseEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'

import { historyIdx, readFrom } from '@/lib/navigation'

/**
 * The "← Back" link at the top of a page. It returns to the page this one was opened
 * from (when the link that opened it passed `useFromHere()` state), else to `fallback`,
 * the page's natural parent.
 *
 * When the page it came from is the previous history entry, it steps back in history
 * instead of pushing a new entry: scroll position comes back and the browser's own back
 * button doesn't then bounce between the two pages.
 */
export function BackLink({ fallback }: { fallback?: { to: string; label: string } }) {
  const location = useLocation()
  const navigate = useNavigate()
  const from = readFrom(location.state)
  const target = from ? { to: from.path, label: from.label } : fallback
  if (!target) return null

  function onClick(event: MouseEvent<HTMLAnchorElement>) {
    // Let new-tab / new-window clicks through untouched.
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)
      return
    const idx = historyIdx()
    if (from?.idx !== undefined && idx !== undefined && idx === from.idx + 1) {
      event.preventDefault()
      navigate(-1)
    }
  }

  return (
    <Link
      to={target.to}
      onClick={onClick}
      className="inline-flex max-w-full items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
    >
      <ArrowLeft className="size-4 shrink-0" aria-hidden />
      <span className="truncate">{target.label}</span>
    </Link>
  )
}
