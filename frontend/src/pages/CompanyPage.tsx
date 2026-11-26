import { ExternalLink, Pencil, Power, RefreshCw } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useParams } from 'react-router'

import { BackLink } from '@/components/ui/back-link'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Skeleton } from '@/components/ui/skeleton'
import { WorkInProgress } from '@/components/ui/progress'
import { Stat } from '@/components/ui/stat'
import {
  errorText,
  SOURCE_LABELS,
  TRIGGER_LABELS,
  useCheckNow,
  useCompanies,
  useCompany,
  useUpdateCompany,
  type FetchSummary,
} from '@/features/openings/companies-api'
import { CompanyForm } from '@/features/openings/CompanyForm'
import { OUTSIDE } from '@/features/openings/parts'
import { isNotFound } from '@/lib/api/client'
import { formatAgo, formatDateTime, formatDuration } from '@/lib/format'

function History(props: { rows: FetchSummary[] }) {
  if (props.rows.length === 0) return <p className="text-sm text-muted-foreground">Not read yet.</p>
  return (
    <ul className="divide-y text-sm">
      {props.rows.map((r) => (
        <li key={r.at} className="flex flex-wrap items-baseline gap-x-4 gap-y-1 py-2">
          <span className="w-48 shrink-0 whitespace-nowrap">{formatDateTime(r.at)}</span>
          <span className="w-28 shrink-0 text-muted-foreground">
            {TRIGGER_LABELS[r.trigger] ?? r.trigger}
          </span>
          {r.status === 'ok' ? (
            <span className="flex-1 tabular-nums">
              <Badge tone="strong">OK</Badge> {r.found} found · {r.added} new
              {r.closed > 0 && ` · ${r.closed} closed`}
              {!r.complete && <span className="text-muted-foreground"> · newest only</span>}
            </span>
          ) : (
            <span className="flex-1">
              <Badge tone="danger">Failed</Badge>{' '}
              <span className="text-destructive">{errorText(r.error_code)}</span>
            </span>
          )}
          <span className="text-muted-foreground tabular-nums">
            {formatDuration(r.duration_ms)} · {r.requests} req
            {r.details ? ` · ${r.details} descriptions (${formatDuration(r.details_ms ?? 0)})` : ''}
          </span>
        </li>
      ))}
    </ul>
  )
}

export function CompanyPage() {
  const { companyKey = '' } = useParams()
  const [watching, setWatching] = useState(false)
  const company = useCompany(companyKey, watching)
  const list = useCompanies()
  const check = useCheckNow(companyKey)
  const update = useUpdateCompany(companyKey)
  const [editing, setEditing] = useState(false)
  const lastAt = company.data?.last?.at

  // After "Check now", poll until a newer read shows up (at most 3 minutes).
  const [checkedFrom, setCheckedFrom] = useState<string | null | undefined>(undefined)
  useEffect(() => {
    if (!watching) return
    if (checkedFrom !== undefined && lastAt && lastAt !== checkedFrom) setWatching(false)
    const stop = window.setTimeout(() => setWatching(false), 180_000)
    return () => window.clearTimeout(stop)
  }, [watching, lastAt, checkedFrom])

  if (company.isPending)
    return (
      <div className="space-y-6">
        <BackLink fallback={{ to: '/openings/companies', label: 'Companies' }} />
        <Skeleton className="h-64" />
      </div>
    )
  if (company.isError)
    return (
      <div className="space-y-6">
        <BackLink fallback={{ to: '/openings/companies', label: 'Companies' }} />
        <EmptyState
          title={isNotFound(company.error) ? 'Company not found' : 'Couldn’t load'}
          description={isNotFound(company.error) ? undefined : company.error.message}
        />
      </div>
    )

  const c = company.data
  return (
    <div className="space-y-6">
      <BackLink fallback={{ to: '/openings/companies', label: 'Companies' }} />
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <h1 className="flex flex-wrap items-center gap-2 text-2xl font-semibold sm:text-3xl">
            {c.name}
            {!c.enabled && <Badge tone="outline">Off</Badge>}
            {!c.valid && <Badge tone="danger">Settings invalid</Badge>}
          </h1>
          <p className="text-muted-foreground">
            {c.sector} · careers site on {SOURCE_LABELS[c.source] ?? c.source}
          </p>
          <a
            href={c.careers_url}
            {...OUTSIDE}
            className="inline-flex items-center gap-1 text-sm text-primary hover:underline"
          >
            {c.careers_url}
            <ExternalLink className="size-3" aria-hidden />
          </a>
        </div>
        {c.can_edit && !editing && (
          <div className="flex flex-wrap gap-2">
            <Button
              variant="outline"
              disabled={!c.valid}
              pending={check.isPending || watching}
              pendingText="Checking…"
              onClick={() =>
                check.mutate(undefined, {
                  onSuccess: () => {
                    setCheckedFrom(lastAt ?? null)
                    setWatching(true)
                  },
                })
              }
            >
              <RefreshCw aria-hidden />
              Check now
            </Button>
            <Button variant="outline" onClick={() => setEditing(true)}>
              <Pencil aria-hidden />
              Edit
            </Button>
            <Button
              variant="ghost"
              pending={update.isPending && !editing}
              pendingText="Saving…"
              onClick={() => {
                const verb = c.enabled ? 'Turn off' : 'Turn on'
                const what = c.enabled
                  ? 'Its openings disappear from the Openings page; published ones stay on the candidate page.'
                  : 'Its openings come back from the next sync.'
                if (window.confirm(`${verb} ${c.name}? ${what}`))
                  update.mutate({ ...c.fields, enabled: !c.enabled })
              }}
            >
              <Power aria-hidden />
              {c.enabled ? 'Turn off' : 'Turn on'}
            </Button>
          </div>
        )}
      </div>
      {watching && (
        <WorkInProgress
          title={`Reading ${c.name}’s careers site…`}
          detail="Usually under a minute. The result appears below in Reads of the careers page."
        />
      )}
      {check.isError && (
        <p role="alert" className="text-sm text-destructive">
          {check.error.message}
        </p>
      )}
      {update.isError && !editing && (
        <p role="alert" className="text-sm text-destructive">
          {update.error.message}
        </p>
      )}

      <Card>
        <CardContent className="pt-4 sm:pt-6">
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Stat label="Open openings now" value={c.open_openings} />
            <Stat label="Last checked" value={c.last ? formatAgo(c.last.at) : 'Not yet'} />
            <Stat label="Last took" value={c.last ? formatDuration(c.last.duration_ms) : '-'} />
            <Stat
              label="Usual time"
              value={
                c.avg_duration_ms !== null && c.avg_duration_ms !== undefined
                  ? formatDuration(c.avg_duration_ms)
                  : '-'
              }
            />
          </dl>
        </CardContent>
      </Card>

      {editing && (
        <Card>
          <CardHeader>
            <CardTitle>Edit {c.name}</CardTitle>
          </CardHeader>
          <CardContent>
            <CompanyForm
              initial={c.fields}
              sectors={list.data?.sectors ?? []}
              maxAgeDays={list.data?.max_age_days ?? 7}
              submitLabel="Save changes"
              saving={update.isPending}
              error={update.isError ? update.error.message : null}
              onSubmit={(fields) => update.mutate(fields, { onSuccess: () => setEditing(false) })}
              onCancel={() => setEditing(false)}
            />
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Reads of the careers page</CardTitle>
        </CardHeader>
        <CardContent>
          <History rows={c.history} />
        </CardContent>
      </Card>

      <p className="text-xs text-muted-foreground">
        Key <code>{c.key}</code> · added {formatDateTime(c.created_at)} · last changed{' '}
        {formatDateTime(c.updated_at)}
        {c.updated_by && ` by ${c.updated_by}`}
        {c.notes && ` · ${c.notes}`}
      </p>
      {!c.can_edit && (
        <p className="text-sm text-muted-foreground">View only: an admin changes companies.</p>
      )}
    </div>
  )
}
