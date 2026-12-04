import { CheckCircle2, XCircle } from 'lucide-react'

import { formatDaysAgo, formatDuration } from '@/lib/format'

import { errorText, type TestResult } from './companies-api'
import { OUTSIDE } from './parts'

/** What a Test found: a careers site's openings, or Global search's first page. */
export function TestOutcome(props: {
  result: TestResult
  maxAgeDays: number
  /** Global search: requests are credits. */
  credits?: boolean
}) {
  const r = props.result
  const unit = props.credits
    ? r.requests === 1
      ? 'credit'
      : 'credits'
    : r.requests === 1
      ? 'request'
      : 'requests'
  if (!r.ok)
    return (
      <div role="alert" className="flex gap-2 rounded-lg bg-destructive/10 p-3 text-sm">
        <XCircle className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />
        <div>
          <p className="font-medium">
            {props.credits ? 'Couldn’t search' : 'Couldn’t read this careers site'}
          </p>
          <p className="text-muted-foreground">
            {errorText(r.error_code)} ({formatDuration(r.duration_ms)}, {r.requests} {unit})
          </p>
        </div>
      </div>
    )
  return (
    <div className="space-y-2 rounded-lg bg-score-strong/10 p-3 text-sm">
      <p className="flex items-center gap-2 font-medium">
        <CheckCircle2 className="size-4 text-score-strong" aria-hidden />
        {props.credits ? 'Found' : 'Read it:'} {r.found} {r.found === 1 ? 'opening' : 'openings'} in
        India from the last {props.maxAgeDays} days
        {!r.complete && !props.credits && ' (the newest ones)'}
      </p>
      <p className="text-muted-foreground">
        Took {formatDuration(r.duration_ms)}, {r.requests} {unit}
        {props.credits && r.requests === 0 && ' (searched recently: from the saved answer)'}.
        {r.found === 0 &&
          (props.credits
            ? ' Nothing recent for this search: try other words.'
            : ' The site works but has nothing recent in India right now.')}
      </p>
      {r.sample.length > 0 && (
        <ul className="space-y-1">
          {r.sample.map((s) => (
            <li key={s.url} className="truncate">
              <a href={s.url} {...OUTSIDE} className="text-primary hover:underline">
                {s.title}
              </a>{' '}
              <span className="text-muted-foreground">
                · {s.location} · {formatDaysAgo(s.posted_at)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
