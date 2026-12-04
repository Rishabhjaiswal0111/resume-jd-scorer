import { Badge } from '@/components/ui/badge'
import { formatDateTime, formatDuration } from '@/lib/format'

import { errorText, TRIGGER_LABELS, type FetchSummary } from './companies-api'

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

/**
 * Past runs, newest first: when, who/what started it, the outcome, and what it cost.
 * `credits`: Global search, where a run costs credits (pages from the saved answer are
 * free) and is never a complete read; otherwise a careers site's requests.
 */
export function FetchHistory(props: { rows: FetchSummary[]; credits?: boolean }) {
  if (props.rows.length === 0)
    return (
      <p className="text-sm text-muted-foreground">
        {props.credits ? 'Not run yet.' : 'Not read yet.'}
      </p>
    )
  return (
    <ul className="divide-y text-sm">
      {props.rows.map((r) => (
        <li key={r.at} className="flex flex-wrap items-baseline gap-x-4 gap-y-1 py-2">
          <span className="shrink-0 whitespace-nowrap sm:w-48">{formatDateTime(r.at)}</span>
          <span className="shrink-0 text-muted-foreground sm:w-28">
            {TRIGGER_LABELS[r.trigger] ?? r.trigger}
          </span>
          {r.status === 'ok' ? (
            <span className="basis-full tabular-nums sm:flex-1 sm:basis-auto">
              <Badge tone="strong">OK</Badge> {r.found} found · {r.added} new
              {r.closed > 0 && ` · ${r.closed} closed`}
              {!r.complete && !props.credits && (
                <span className="text-muted-foreground"> · newest only</span>
              )}
            </span>
          ) : r.status === 'skipped' ? (
            <span className="basis-full sm:flex-1 sm:basis-auto">
              <Badge tone="outline">Skipped</Badge>{' '}
              <span className="text-muted-foreground">{errorText(r.error_code)}</span>
            </span>
          ) : (
            <span className="basis-full sm:flex-1 sm:basis-auto">
              <Badge tone="danger">Failed</Badge>{' '}
              <span className="text-destructive">{errorText(r.error_code)}</span>
            </span>
          )}
          <span className="basis-full text-xs text-muted-foreground tabular-nums sm:basis-auto sm:text-sm">
            {formatDuration(r.duration_ms)} ·{' '}
            {props.credits
              ? plural(r.credits ?? r.requests, 'credit', 'credits') +
                (r.cached_pages ? ` · ${plural(r.cached_pages, 'saved page', 'saved pages')}` : '')
              : `${r.requests} req`}
            {r.details ? ` · ${r.details} descriptions (${formatDuration(r.details_ms ?? 0)})` : ''}
          </span>
        </li>
      ))}
    </ul>
  )
}
