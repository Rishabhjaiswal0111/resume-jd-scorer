import { Building2, ChevronLeft, ChevronRight, Plus, Search, X } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router'

import { Button, buttonVariants } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Input } from '@/components/ui/input'
import { PageHeader } from '@/components/ui/page-header'
import { SegmentedControl } from '@/components/ui/segmented-control'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs } from '@/components/ui/tabs'
import {
  EMPTY_FILTERS,
  filtersToParams,
  isSyncing,
  PAGE_SIZE,
  paramsToFilters,
  useOpenings,
  type FacetOption,
  type OpeningFilters,
} from '@/features/openings/api'
import { isAdmin, useMe } from '@/features/auth/api'
import { BoardPanel, OpeningRow, SyncLine } from '@/features/openings/parts'
import { useFromHere } from '@/lib/navigation'
import { cn } from '@/lib/utils'

function FacetSelect(props: {
  label: string
  all: string
  value: string
  options: FacetOption[]
  onChange: (value: string) => void
}) {
  // A value the current counts don't include (e.g. 0 left) stays selectable, so it shows.
  const options =
    props.value && !props.options.some((o) => o.key === props.value)
      ? [...props.options, { key: props.value, label: props.value, count: 0 }]
      : props.options
  return (
    <Select
      aria-label={props.label}
      value={props.value}
      onChange={(e) => props.onChange(e.target.value)}
      className="w-full min-w-0 sm:w-auto sm:max-w-52"
    >
      <option value="">{props.all}</option>
      {options.map((o) => (
        <option key={o.key} value={o.key}>
          {o.label} ({o.count})
        </option>
      ))}
    </Select>
  )
}

export function OpeningsPage() {
  const [params, setParams] = useSearchParams()
  const location = useLocation()
  const filters = paramsToFilters(params)
  const [draft, setDraft] = useState(filters.q)
  const openings = useOpenings(filters)
  const me = useMe()
  const data = openings.data
  const fromHere = useFromHere(filters.published ? 'Published openings' : 'Openings')

  useEffect(() => setDraft(filters.q), [filters.q])

  function update(next: Partial<OpeningFilters>) {
    // Any filter change goes back to the first page.
    const merged = { ...filters, page: 0, ...next }
    setParams(filtersToParams(merged), { replace: true, state: location.state })
    if (next.page !== undefined) window.scrollTo({ top: 0 })
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    update({ q: draft })
  }

  const facets = data?.facets
  const filtered =
    filters.q ||
    filters.track ||
    filters.family ||
    filters.sector ||
    filters.company ||
    filters.city ||
    filters.seniority ||
    filters.mba
  const pages = data ? Math.ceil(data.total / PAGE_SIZE) : 0
  const syncing = isSyncing(data?.sync)

  return (
    <div className="space-y-6">
      <PageHeader
        title="Job openings"
        description="Publish the openings your candidates should see. They apply on the company’s own page."
        actions={
          <>
            <Link
              to="/openings/companies"
              state={fromHere}
              className={buttonVariants({ variant: 'outline' })}
            >
              <Building2 aria-hidden />
              Companies
            </Link>
            <Link
              to="/openings/new"
              state={fromHere}
              className={buttonVariants({ variant: 'default' })}
            >
              <Plus aria-hidden />
              Add opening
            </Link>
          </>
        }
      />

      <div className="space-y-4">
        <Tabs
          label="Which openings"
          value={filters.published ? 'published' : 'all'}
          onChange={(v) => update({ ...EMPTY_FILTERS, published: v === 'published' })}
          tabs={[
            { value: 'all', label: 'All openings' },
            { value: 'published', label: 'Published', count: data?.board.count },
          ]}
        />

        {filters.published && data && <BoardPanel board={data.board} />}
        {!filters.published && data && (
          <SyncLine
            sync={data.sync}
            companies={data.companies_enabled}
            maxAgeDays={data.max_age_days}
            canStart={isAdmin(me.data)}
          />
        )}

        <form onSubmit={submit} role="search" className="relative">
          <Search
            className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden
          />
          <Input
            type="search"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onBlur={() => draft !== filters.q && update({ q: draft })}
            placeholder="Search title, company, city… (Enter)"
            aria-label="Search openings"
            className="pl-9"
          />
        </form>

        {facets && (
          <div className="flex flex-wrap items-center gap-2">
            <SegmentedControl
              label="Track"
              value={filters.track || 'all'}
              onChange={(v) => update({ track: v === 'all' ? '' : v })}
              options={[
                { value: 'all', label: 'All' },
                ...facets.tracks.map((t) => ({ value: t.key, label: `${t.label} · ${t.count}` })),
              ]}
            />
            {/* Two per row on phones; in line with the rest from sm up. */}
            <div className="grid w-full grid-cols-2 gap-2 sm:contents">
              <FacetSelect
                label="Role"
                all="All roles"
                value={filters.family}
                options={facets.families}
                onChange={(family) => update({ family })}
              />
              <FacetSelect
                label="City"
                all="All cities"
                value={filters.city}
                options={facets.cities}
                onChange={(city) => update({ city })}
              />
              <FacetSelect
                label="Sector"
                all="All sectors"
                value={filters.sector}
                options={facets.sectors}
                onChange={(sector) => update({ sector })}
              />
              <FacetSelect
                label="Company"
                all="All companies"
                value={filters.company}
                options={facets.companies}
                onChange={(company) => update({ company })}
              />
              <FacetSelect
                label="Level"
                all="All levels"
                value={filters.seniority}
                options={facets.seniorities}
                onChange={(seniority) => update({ seniority })}
              />
            </div>
            <label className="inline-flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={filters.mba}
                onChange={(e) => update({ mba: e.target.checked })}
                className="size-4 accent-primary"
              />
              Asks for MBA / PGDM ({facets.mba})
            </label>
            {filtered && (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => update({ ...EMPTY_FILTERS, published: filters.published })}
              >
                <X aria-hidden />
                Clear filters
              </Button>
            )}
          </div>
        )}
      </div>

      {openings.isPending && <Skeleton className="h-96" />}
      {openings.isError && (
        <p role="alert" className="text-sm text-destructive">
          {openings.error.message}
        </p>
      )}

      {data && data.items.length === 0 && (
        <>
          {filters.published && !filtered ? (
            <EmptyState
              title="Nothing published yet"
              description="Publish openings from All openings; they appear here and on the candidate jobs page."
              action={
                <Button onClick={() => update({ published: false })}>See all openings</Button>
              }
            />
          ) : syncing && !filtered ? (
            <EmptyState
              title="Gathering openings…"
              description="Reading each company’s careers site. Openings appear here as they come in."
            />
          ) : filtered ? (
            <EmptyState
              title="No openings match"
              description="Try fewer filters or other words."
              action={
                <Button
                  variant="outline"
                  onClick={() => update({ ...EMPTY_FILTERS, published: filters.published })}
                >
                  Clear filters
                </Button>
              }
            />
          ) : (
            <EmptyState
              title="No openings yet"
              description="Use Refresh above to gather openings from the companies’ careers sites."
            />
          )}
        </>
      )}

      {data && data.items.length > 0 && (
        <section
          aria-label="Openings"
          className={cn('space-y-3', openings.isPlaceholderData && 'opacity-60')}
        >
          <p className="text-sm text-muted-foreground" aria-live="polite">
            {data.total.toLocaleString()} {data.total === 1 ? 'opening' : 'openings'}
            {filters.published ? ' published' : ''}, newest first
          </p>
          <Card>
            <ul className="divide-y">
              {data.items.map((item) => (
                <OpeningRow key={item.id} item={item} linkState={fromHere} />
              ))}
            </ul>
          </Card>
          {pages > 1 && (
            <nav aria-label="Pages" className="flex items-center justify-between gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={filters.page === 0}
                onClick={() => update({ page: filters.page - 1 })}
              >
                <ChevronLeft aria-hidden />
                Newer
              </Button>
              <span className="text-sm text-muted-foreground tabular-nums">
                Page {filters.page + 1} of {pages}
              </span>
              <Button
                variant="outline"
                size="sm"
                disabled={filters.page + 1 >= pages}
                onClick={() => update({ page: filters.page + 1 })}
              >
                Older
                <ChevronRight aria-hidden />
              </Button>
            </nav>
          )}
        </section>
      )}
    </div>
  )
}
