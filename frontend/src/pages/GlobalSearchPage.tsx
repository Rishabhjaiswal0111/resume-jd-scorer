import { List, Pencil, Power, RefreshCw } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'

import { BackLink } from '@/components/ui/back-link'
import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { WorkInProgress } from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'
import { Stat } from '@/components/ui/stat'
import { FetchHistory } from '@/features/openings/FetchHistory'
import {
  useGlobalSearch,
  useRunGlobalSearch,
  useUpdateGlobalSearch,
} from '@/features/openings/global-search-api'
import { GlobalSearchForm } from '@/features/openings/GlobalSearchForm'
import { formatAgo, formatDateTime } from '@/lib/format'
import { useFromHere } from '@/lib/navigation'

const BACK = { to: '/openings', label: 'Openings' }

/**
 * Open Search, "Global search" in code (docs/adr/0017): job-board openings found by searches, apart from the
 * company list. Its searches, schedule, credits this month and past runs; admins edit
 * and run it.
 */
export function GlobalSearchPage() {
  const [watching, setWatching] = useState(false)
  const page = useGlobalSearch(watching)
  const run = useRunGlobalSearch()
  const update = useUpdateGlobalSearch()
  const [editing, setEditing] = useState(false)
  const fromHere = useFromHere('Open Search')
  const lastAt = page.data?.last?.at

  // After "Search now", poll until a newer run shows up (at most 2 minutes).
  const [ranFrom, setRanFrom] = useState<string | null | undefined>(undefined)
  useEffect(() => {
    if (!watching) return
    if (ranFrom !== undefined && lastAt && lastAt !== ranFrom) setWatching(false)
    const stop = window.setTimeout(() => setWatching(false), 120_000)
    return () => window.clearTimeout(stop)
  }, [watching, lastAt, ranFrom])

  if (page.isPending)
    return (
      <div className="space-y-6">
        <BackLink fallback={BACK} />
        <Skeleton className="h-64" />
      </div>
    )
  if (page.isError)
    return (
      <div className="space-y-6">
        <BackLink fallback={BACK} />
        <EmptyState title="Couldn’t load" description={page.error.message} />
      </div>
    )

  const g = page.data
  const { credits } = g
  return (
    <div className="space-y-6">
      <BackLink fallback={BACK} />
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 space-y-1">
          <h1 className="flex flex-wrap items-center gap-2 text-2xl font-semibold sm:text-3xl">
            Open Search
            {!g.fields.enabled && <Badge tone="outline">Off</Badge>}
          </h1>
          <p className="text-muted-foreground">
            {g.fields.queries.map((q) => `“${q}”`).join(' · ')}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link
            to="/openings?origin=global"
            state={fromHere}
            className={buttonVariants({ variant: 'outline' })}
          >
            <List aria-hidden />
            Openings
          </Link>
          {g.can_edit && !editing && (
            <>
              <Button
                variant="outline"
                disabled={!credits.key_set}
                pending={run.isPending || watching}
                pendingText="Searching…"
                onClick={() =>
                  run.mutate(undefined, {
                    onSuccess: () => {
                      setRanFrom(lastAt ?? null)
                      setWatching(true)
                    },
                  })
                }
              >
                <RefreshCw aria-hidden />
                Search now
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
                  const on = g.fields.enabled
                  const what = on
                    ? 'It stops running; its openings leave the list.'
                    : 'It runs again on its schedule.'
                  if (window.confirm(`${on ? 'Turn off' : 'Turn on'} Open Search? ${what}`))
                    update.mutate({ ...g.fields, enabled: !on })
                }}
              >
                <Power aria-hidden />
                {g.fields.enabled ? 'Turn off' : 'Turn on'}
              </Button>
            </>
          )}
        </div>
      </div>

      {!credits.key_set && (
        <p role="status" className="rounded-lg bg-muted px-4 py-3 text-sm">
          No API key is set (JSEARCH_API_KEY), so nothing is searched.
        </p>
      )}
      {watching && (
        <WorkInProgress
          title="Searching…"
          detail="A few seconds. A search run recently is read from the saved answer, free."
        />
      )}
      {run.isError && (
        <p role="alert" className="text-sm text-destructive">
          {run.error.message}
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
            <Stat label="Open openings now" value={g.open_openings} />
            <Stat label="Last run" value={g.last ? formatAgo(g.last.at) : 'Not yet'} />
            <Stat label="Credits this month" value={`${credits.used} / ${credits.limit}`} />
            <Stat
              label="Next run"
              value={credits.next_run_at ? formatDateTime(credits.next_run_at) : 'Off'}
            />
          </dl>
        </CardContent>
      </Card>

      {editing && (
        <Card>
          <CardHeader>
            <CardTitle>Edit Open Search</CardTitle>
          </CardHeader>
          <CardContent>
            <GlobalSearchForm
              initial={g.fields}
              maxAgeDays={g.max_age_days}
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
          <CardTitle>Runs</CardTitle>
        </CardHeader>
        <CardContent>
          <FetchHistory rows={g.history} credits />
        </CardContent>
      </Card>

      <p className="text-xs text-muted-foreground">
        Last changed {formatDateTime(g.updated_at)}
        {g.updated_by && ` by ${g.updated_by}`}
      </p>
    </div>
  )
}
