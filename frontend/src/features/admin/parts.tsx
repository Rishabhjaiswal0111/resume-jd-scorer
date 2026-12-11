import { Badge } from '@/components/ui/badge'
import { formatDateTime } from '@/lib/format'

import { actionLabel, type HistoryRow } from './api'

/** Shared pieces of the admin console, so every tab shows a status and a change alike. */

const STATUS_TONE = {
  trial: 'accent',
  active: 'strong',
  suspended: 'danger',
  ended: 'outline',
} as const

/** A plan status ("trial · 8d" while a trial runs). */
export function StatusBadge({ status, daysLeft }: { status: string; daysLeft?: number | null }) {
  return (
    <Badge tone={STATUS_TONE[status as keyof typeof STATUS_TONE] ?? 'outline'}>
      {status}
      {status === 'trial' && daysLeft !== null && daysLeft !== undefined && ` · ${daysLeft}d`}
    </Badge>
  )
}

/** One History line: what, who, when, why. */
export function HistoryItem({ row }: { row: HistoryRow }) {
  return (
    <>
      <span className="font-medium">{actionLabel(row.action)}</span>
      <span className="text-muted-foreground">
        {' '}
        · {row.actor ?? 'system'} · {formatDateTime(row.at)}
        {row.reason && ` · ${row.reason}`}
      </span>
    </>
  )
}
