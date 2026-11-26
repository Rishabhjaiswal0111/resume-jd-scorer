import { ChevronRight, ExternalLink, Loader2, Lock, Plus } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { BackLink } from '@/components/ui/back-link'
import { Badge } from '@/components/ui/badge'
import { buttonVariants } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Input } from '@/components/ui/input'
import { PageHeader } from '@/components/ui/page-header'
import { SegmentedControl } from '@/components/ui/segmented-control'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Stat } from '@/components/ui/stat'
import {
  errorText,
  SOURCE_LABELS,
  TRIGGER_LABELS,
  useCompanies,
  type CompanyRow,
  type SyncRun,
} from '@/features/openings/companies-api'
import { OUTSIDE } from '@/features/openings/parts'
import { formatAgo, formatDuration } from '@/lib/format'
import { useFromHere, type NavState } from '@/lib/navigation'

type Show = 'all' | 'on' | 'off' | 'failed'

const host = (url: string) => {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

export function LastRead(props: { row: CompanyRow }) {
  const last = props.row.last
  if (!last) return <span className="text-muted-foreground">Not read yet</span>
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <Badge tone={last.status === 'ok' ? 'strong' : 'danger'}>
        {last.status === 'ok' ? 'OK' : 'Failed'}
      </Badge>
      <span title={new Date(last.at).toLocaleString()}>{formatAgo(last.at)}</span>
    </span>
  )
}

function CompanyCards(props: { rows: CompanyRow[]; state: NavState }) {
  return (
    <ul className="divide-y md:hidden">
      {props.rows.map((c) => (
        <li key={c.key}>
          <Link
            to={`/openings/companies/${c.key}`}
            state={props.state}
            className="flex items-center gap-3 px-4 py-3"
          >
            <div className="min-w-0 flex-1 space-y-1">
              <p className="flex items-center gap-2 font-medium">
                <span className="truncate">{c.name}</span>
                {!c.enabled && <Badge tone="outline">Off</Badge>}
              </p>
              <p className="truncate text-xs text-muted-foreground">
                {c.sector} · {SOURCE_LABELS[c.source] ?? c.source}
              </p>
              <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                <LastRead row={c} />
                {c.last && <span>· took {formatDuration(c.last.duration_ms)}</span>}
                <span>· {c.open_openings} open</span>
              </p>
            </div>
            <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />
          </Link>
        </li>
      ))}
    </ul>
  )
}

function CompanyTable(props: { rows: CompanyRow[]; state: NavState }) {
  const navigate = useNavigate()
  return (
    <div className="hidden overflow-x-auto md:block">
      <table className="w-full text-left text-sm">
        <thead className="text-muted-foreground">
          <tr className="border-b">
            <th className="px-4 py-2 font-medium">Company</th>
            <th className="py-2 pr-4 font-medium">Careers page</th>
            <th className="py-2 pr-4 font-medium">Last checked</th>
            <th className="py-2 pr-4 text-right font-medium">Open now</th>
            <th className="py-2 pr-4 text-right font-medium">Took</th>
          </tr>
        </thead>
        <tbody>
          {props.rows.map((c) => (
            <tr
              key={c.key}
              className="cursor-pointer border-b align-top last:border-0 hover:bg-muted/40"
              onClick={() => navigate(`/openings/companies/${c.key}`, { state: props.state })}
            >
              <td className="px-4 py-2.5">
                <Link
                  to={`/openings/companies/${c.key}`}
                  state={props.state}
                  className="font-medium hover:text-primary"
                  onClick={(e) => e.stopPropagation()}
                >
                  {c.name}
                </Link>
                {!c.enabled && (
                  <Badge tone="outline" className="ml-2">
                    Off
                  </Badge>
                )}
                {!c.valid && (
                  <Badge tone="danger" className="ml-2">
                    Settings invalid
                  </Badge>
                )}
                <p className="text-xs text-muted-foreground">{c.sector}</p>
              </td>
              <td className="py-2.5 pr-4">
                <a
                  href={c.careers_url}
                  {...OUTSIDE}
                  onClick={(e) => e.stopPropagation()}
                  className="inline-flex items-center gap-1 text-primary hover:underline"
                >
                  {host(c.careers_url)}
                  <ExternalLink className="size-3" aria-hidden />
                </a>
                <p className="text-xs text-muted-foreground">
                  {SOURCE_LABELS[c.source] ?? c.source}
                </p>
              </td>
              <td className="py-2.5 pr-4 whitespace-nowrap">
                <LastRead row={c} />
                {c.last?.status === 'failed' && (
                  <p className="max-w-56 text-xs whitespace-normal text-destructive">
                    {errorText(c.last.error_code)}
                  </p>
                )}
              </td>
              <td className="py-2.5 pr-4 text-right tabular-nums">{c.open_openings}</td>
              <td className="py-2.5 pr-4 text-right whitespace-nowrap tabular-nums">
                {c.last ? formatDuration(c.last.duration_ms) : '-'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function SyncRuns(props: { syncs: SyncRun[] }) {
  if (props.syncs.length === 0) return null
  return (
    <Card>
      <CardHeader>
        <CardTitle>Recent syncs</CardTitle>
      </CardHeader>
      <CardContent>
        <ul className="divide-y text-sm">
          {props.syncs.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2">
              <span className="w-28 shrink-0" title={new Date(s.started_at).toLocaleString()}>
                {formatAgo(s.started_at)}
              </span>
              <span className="min-w-40 flex-1">
                {s.company ? `Check: ${s.company}` : `All companies (${s.companies})`}
                <span className="text-muted-foreground">
                  {' '}
                  · {TRIGGER_LABELS[s.trigger] ?? s.trigger}
                  {s.started_by && ` by ${s.started_by}`}
                </span>
              </span>
              {s.status === 'running' ? (
                <Badge tone="accent">
                  <Loader2 className="size-3 animate-spin" aria-hidden />
                  Running
                </Badge>
              ) : (
                <span className="text-muted-foreground tabular-nums">
                  {s.duration_ms !== null && s.duration_ms !== undefined
                    ? formatDuration(s.duration_ms)
                    : '-'}{' '}
                  · {s.seen.toLocaleString()} openings · {s.added} new
                  {s.companies_failed > 0 && (
                    <span className="text-destructive"> · {s.companies_failed} failed</span>
                  )}
                  {s.status === 'failed' && <span className="text-destructive"> · failed</span>}
                </span>
              )}
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}

/**
 * Where openings come from: each company's careers page, when it was last read, what came
 * back and how long it took. Recruiters see it; only admins change it.
 */
export function CompaniesPage() {
  const companies = useCompanies()
  const [q, setQ] = useState('')
  const [sector, setSector] = useState('')
  const [show, setShow] = useState<Show>('all')
  const fromHere = useFromHere('Companies')
  const data = companies.data

  const rows = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean)
    return (data?.companies ?? []).filter(
      (c) =>
        (!sector || c.sector === sector) &&
        (show === 'all' ||
          (show === 'on' && c.enabled) ||
          (show === 'off' && !c.enabled) ||
          (show === 'failed' && c.last?.status === 'failed')) &&
        words.every((w) => `${c.name} ${c.careers_url} ${c.source}`.toLowerCase().includes(w)),
    )
  }, [data, q, sector, show])

  const lastFull = data?.syncs.find((s) => !s.company && s.status !== 'running')
  const failed = data?.companies.filter((c) => c.enabled && c.last?.status === 'failed').length

  return (
    <div className="space-y-6">
      <BackLink fallback={{ to: '/openings', label: 'Openings' }} />
      <PageHeader
        title="Companies & careers pages"
        description={`Where openings come from: each company’s own careers page, read for openings in India from the last ${data?.max_age_days ?? 7} days.`}
        actions={
          data?.can_edit ? (
            <Link
              to="/openings/companies/new"
              state={fromHere}
              className={buttonVariants({ variant: 'default' })}
            >
              <Plus aria-hidden />
              Add company
            </Link>
          ) : data ? (
            <span className="inline-flex items-center gap-1.5 text-sm text-muted-foreground">
              <Lock className="size-4" aria-hidden />
              View only: an admin changes this list
            </span>
          ) : null
        }
      />

      {companies.isPending && <Skeleton className="h-96" />}
      {companies.isError && (
        <p role="alert" className="text-sm text-destructive">
          {companies.error.message}
        </p>
      )}

      {data && (
        <>
          <Card>
            <CardContent className="pt-4 sm:pt-6">
              <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
                <Stat label="Companies on" value={`${data.enabled} of ${data.companies.length}`} />
                <Stat
                  label="Last read of all sites"
                  value={
                    lastFull
                      ? `${formatAgo(lastFull.started_at)}${lastFull.duration_ms ? ` · took ${formatDuration(lastFull.duration_ms)}` : ''}`
                      : '-'
                  }
                />
                <Stat
                  label="Openings found"
                  value={lastFull ? lastFull.seen.toLocaleString() : '-'}
                />
                <Stat label="Sites failing" value={failed ?? 0} />
              </dl>
            </CardContent>
          </Card>

          <section className="space-y-3" aria-label="Companies">
            <div className="flex flex-wrap items-center gap-2">
              <Input
                type="search"
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="Search company or careers site…"
                aria-label="Search companies"
                className="min-w-0 flex-1 sm:max-w-xs"
              />
              <Select
                aria-label="Sector"
                value={sector}
                onChange={(e) => setSector(e.target.value)}
                className="w-full sm:w-56"
              >
                <option value="">All sectors</option>
                {data.sectors.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </Select>
              <SegmentedControl
                label="Show"
                value={show}
                onChange={setShow}
                options={[
                  { value: 'all', label: 'All' },
                  { value: 'on', label: 'On' },
                  { value: 'off', label: 'Off' },
                  { value: 'failed', label: 'Failing' },
                ]}
              />
            </div>
            {rows.length === 0 ? (
              <EmptyState title="No companies match" description="Try other words or filters." />
            ) : (
              <Card className="overflow-hidden">
                <CompanyCards rows={rows} state={fromHere} />
                <CompanyTable rows={rows} state={fromHere} />
              </Card>
            )}
          </section>

          <SyncRuns syncs={data.syncs} />
        </>
      )}
    </div>
  )
}
