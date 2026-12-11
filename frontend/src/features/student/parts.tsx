import { Plus, Search } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Field } from '@/components/ui/field'
import { Input, Textarea } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { formatDate } from '@/lib/format'
import { useFromHere } from '@/lib/navigation'

import {
  FIT_LABEL,
  READINESS_LABEL,
  TRACKER_LABEL,
  useAddJob,
  useFeed,
  useFollows,
  useGaps,
  useOpenSearch,
  useSetFollows,
  useTracked,
  type FeedOpening,
  type TrackedJob,
  type TrackerStatus,
} from './api'

const READY_TONE = { ready: 'strong', almost: 'medium', not_yet: 'outline' } as const
const FIT_TONE = { many: 'strong', some: 'medium', few: 'outline' } as const

export function ReadinessBadge({ job }: { job: Pick<TrackedJob, 'readiness'> }) {
  return (
    <Badge tone={READY_TONE[job.readiness.level]}>{READINESS_LABEL[job.readiness.level]}</Badge>
  )
}

export function TrackerSelect({
  value,
  onChange,
  disabled,
}: {
  value: TrackerStatus | null | undefined
  onChange: (value: TrackerStatus | null) => void
  disabled?: boolean
}) {
  return (
    <Select
      aria-label="Application status"
      className="h-8 w-auto text-xs"
      value={value ?? ''}
      disabled={disabled}
      onChange={(e) => onChange((e.target.value || null) as TrackerStatus | null)}
    >
      <option value="">No status</option>
      {(Object.keys(TRACKER_LABEL) as TrackerStatus[]).map((s) => (
        <option key={s} value={s}>
          {TRACKER_LABEL[s]}
        </option>
      ))}
    </Select>
  )
}

/** My jobs: each added job with its match, readiness and next step. */
export function TrackedList() {
  const tracked = useTracked()
  const linkState = useFromHere('Jobs')
  if (tracked.isPending) return <Skeleton className="h-48" />
  if (tracked.isError)
    return (
      <p role="alert" className="text-sm text-destructive">
        {tracked.error.message}
      </p>
    )
  if (!tracked.data.jobs.length)
    return <EmptyState title="No jobs yet" description="Add one from Find jobs." />
  return (
    <Card>
      <ul className="divide-y">
        {tracked.data.jobs.map((j) => {
          const scored = j.match?.status === 'scored'
          return (
            <li
              key={j.job_id}
              className="flex flex-col gap-2 px-4 py-4 sm:flex-row sm:items-center"
            >
              <div className="min-w-0 flex-1 space-y-1">
                <Link
                  to={`/my/tracked/${j.job_id}`}
                  state={linkState}
                  className="block font-medium hover:text-primary"
                >
                  {j.title}
                </Link>
                <p className="text-sm text-muted-foreground">
                  {j.company ?? 'Pasted job'}
                  {j.closes_at && ` · apply by ${formatDate(j.closes_at)}`}
                </p>
                <p className="text-xs text-muted-foreground">{j.readiness.next_step}</p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                {scored && j.match?.score && (
                  <span className="text-sm font-medium tabular-nums">{j.match.score}</span>
                )}
                <ReadinessBadge job={j} />
                {j.tracker_status && (
                  <Badge tone="outline">{TRACKER_LABEL[j.tracker_status]}</Badge>
                )}
              </div>
            </li>
          )
        })}
      </ul>
    </Card>
  )
}

/** What the resume doesn't show across every checked job. */
export function GapsCard() {
  const gaps = useGaps()
  if (!gaps.data || gaps.data.jobs_checked < 2 || !gaps.data.gaps.length) return null
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">What to work on</CardTitle>
      </CardHeader>
      <CardContent className="space-y-2 pb-4">
        <ul className="space-y-1.5 text-sm">
          {gaps.data.gaps.slice(0, 5).map((g) => (
            <li key={g.requirement} className="flex items-baseline justify-between gap-3">
              <span className="min-w-0">{g.requirement}</span>
              <span className="shrink-0 text-xs text-muted-foreground">
                {g.jobs} of {gaps.data.jobs_checked} jobs
              </span>
            </li>
          ))}
        </ul>
        {gaps.data.locked > 0 && (
          <p className="text-xs text-muted-foreground">
            {gaps.data.locked} more on{' '}
            <Link to="/my/plan" className="font-medium text-primary hover:underline">
              Standard
            </Link>
          </p>
        )}
      </CardContent>
    </Card>
  )
}

function AddButton({ opening, onError }: { opening: FeedOpening; onError: (e: unknown) => void }) {
  const add = useAddJob()
  if (opening.added_job_id)
    return (
      <Link to={`/my/tracked/${opening.added_job_id}`} className="text-sm text-primary">
        Open
      </Link>
    )
  return (
    <Button
      size="sm"
      variant="outline"
      pending={add.isPending}
      pendingText="Adding…"
      onClick={() => add.mutate({ opening_id: opening.id }, { onError })}
    >
      <Plus aria-hidden />
      Add
    </Button>
  )
}

export function OpeningRows({
  openings,
  onError,
}: {
  openings: FeedOpening[]
  onError: (e: unknown) => void
}) {
  return (
    <Card>
      <ul className="divide-y">
        {openings.map((o) => (
          <li key={o.id} className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-center">
            <div className="min-w-0 flex-1 space-y-1">
              <a
                href={o.url}
                target="_blank"
                rel="noreferrer"
                className="block font-medium hover:text-primary"
              >
                {o.title}
              </a>
              <p className="text-sm text-muted-foreground">
                <span className="font-medium text-foreground">{o.company}</span>
                {o.location && ` · ${o.location}`}
                {o.closes_at && ` · apply by ${formatDate(o.closes_at)}`}
              </p>
              <div className="flex flex-wrap gap-1.5">
                {o.fit && <Badge tone={FIT_TONE[o.fit]}>{FIT_LABEL[o.fit]}</Badge>}
                {o.from_open_search && <Badge tone="outline">Open Search</Badge>}
              </div>
            </div>
            <div className="shrink-0">
              <AddButton opening={o} onError={onError} />
            </div>
          </li>
        ))}
      </ul>
    </Card>
  )
}

/** Pick the companies whose openings fill the feed (Free: up to 10, once a week). */
export function FollowPicker({ onDone }: { onDone: () => void }) {
  const follows = useFollows()
  const save = useSetFollows()
  const [picked, setPicked] = useState<Set<string> | null>(null)
  if (!follows.data) return <Skeleton className="h-40" />
  const chosen = picked ?? new Set(follows.data.followed)
  const limit = follows.data.limit
  const full = limit !== null && chosen.size >= limit
  return (
    <Card>
      <CardContent className="space-y-3 pt-4">
        <p className="text-sm font-medium">
          Companies{' '}
          {limit !== null && (
            <span className="text-muted-foreground">
              ({chosen.size} of {limit})
            </span>
          )}
        </p>
        <ul className="grid max-h-72 grid-cols-1 gap-1 overflow-y-auto sm:grid-cols-2">
          {follows.data.companies.map((c) => {
            const on = chosen.has(c.key)
            return (
              <li key={c.key}>
                <label className="flex items-center gap-2 rounded px-2 py-1 text-sm hover:bg-muted">
                  <input
                    type="checkbox"
                    checked={on}
                    disabled={!on && full}
                    onChange={() => {
                      const next = new Set(chosen)
                      if (on) next.delete(c.key)
                      else next.add(c.key)
                      setPicked(next)
                    }}
                  />
                  <span className="min-w-0 flex-1 truncate">{c.name}</span>
                  {c.fresher_this_week > 0 && (
                    <span className="text-xs text-muted-foreground">{c.fresher_this_week} new</span>
                  )}
                </label>
              </li>
            )
          })}
        </ul>
        {follows.data.next_change_at && (
          <p className="text-xs text-muted-foreground">
            Next change on {formatDate(follows.data.next_change_at)}
          </p>
        )}
        {save.isError && (
          <p role="alert" className="text-sm text-destructive">
            {save.error.message}
          </p>
        )}
        <div className="flex gap-2">
          <Button
            size="sm"
            pending={save.isPending}
            pendingText="Saving…"
            onClick={() => save.mutate([...chosen], { onSuccess: onDone })}
          >
            Save
          </Button>
          <Button size="sm" variant="ghost" onClick={onDone}>
            Cancel
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}

function PasteJob({ onError }: { onError: (e: unknown) => void }) {
  const add = useAddJob()
  const [title, setTitle] = useState('')
  const [company, setCompany] = useState('')
  const [text, setText] = useState('')
  function submit(event: FormEvent) {
    event.preventDefault()
    add.mutate(
      { title: title.trim() || undefined, company: company.trim() || undefined, description: text },
      {
        onError,
        onSuccess: () => {
          setTitle('')
          setCompany('')
          setText('')
        },
      },
    )
  }
  return (
    <form onSubmit={submit} className="space-y-3">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field id="paste-title" label="Job title" optional>
          <Input
            id="paste-title"
            value={title}
            maxLength={200}
            onChange={(e) => setTitle(e.target.value)}
          />
        </Field>
        <Field id="paste-company" label="Company" optional>
          <Input
            id="paste-company"
            value={company}
            maxLength={200}
            onChange={(e) => setCompany(e.target.value)}
          />
        </Field>
      </div>
      <Field id="paste-jd" label="Job description">
        <Textarea
          id="paste-jd"
          rows={6}
          required
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      </Field>
      <Button
        type="submit"
        pending={add.isPending}
        pendingText="Adding…"
        disabled={text.trim().length < 200}
      >
        <Plus aria-hidden />
        Add job
      </Button>
    </form>
  )
}

/** Find jobs: the feed, Open Search and a pasted JD. */
export function FindJobs({ onError }: { onError: (e: unknown) => void }) {
  const [q, setQ] = useState('')
  const [picking, setPicking] = useState(false)
  const [mode, setMode] = useState<'feed' | 'search' | 'paste'>('feed')
  const feed = useFeed({ q: q.trim() || undefined }, mode === 'feed')
  const search = useOpenSearch()
  const [query, setQuery] = useState('')

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        {(['feed', 'search', 'paste'] as const).map((m) => (
          <Button
            key={m}
            size="sm"
            variant={mode === m ? 'default' : 'outline'}
            onClick={() => setMode(m)}
          >
            {m === 'feed' ? 'Feed' : m === 'search' ? 'Open Search' : 'Paste a job'}
          </Button>
        ))}
      </div>
      {mode === 'feed' && (
        <>
          {picking ? (
            <FollowPicker onDone={() => setPicking(false)} />
          ) : (
            <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
              {feed.data && !feed.data.all_companies && (
                <span>
                  {feed.data.followed} companies
                  {feed.data.delayed_hours > 0 &&
                    ` · new jobs shown after ${feed.data.delayed_hours} h`}
                </span>
              )}
              {feed.data && !feed.data.all_companies && (
                <Button size="sm" variant="ghost" onClick={() => setPicking(true)}>
                  Change
                </Button>
              )}
            </div>
          )}
          <Input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search title or company…"
            aria-label="Search the feed"
          />
          {feed.isPending && <Skeleton className="h-48" />}
          {feed.isError && (
            <p role="alert" className="text-sm text-destructive">
              {feed.error.message}
            </p>
          )}
          {feed.data &&
            (feed.data.openings.length ? (
              <OpeningRows openings={feed.data.openings} onError={onError} />
            ) : (
              <EmptyState
                title="Nothing new yet"
                action={
                  !feed.data.all_companies ? (
                    <Button size="sm" onClick={() => setPicking(true)}>
                      Pick companies
                    </Button>
                  ) : undefined
                }
              />
            ))}
        </>
      )}
      {mode === 'search' && (
        <>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault()
              if (query.trim().length >= 2) search.mutate(query.trim(), { onError })
            }}
          >
            <Input
              value={query}
              maxLength={120}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g. management trainee mumbai"
              aria-label="Open Search"
            />
            <Button type="submit" pending={search.isPending} pendingText="Searching…">
              <Search aria-hidden />
              Search
            </Button>
          </form>
          {search.data &&
            (search.data.openings.length ? (
              <OpeningRows openings={search.data.openings} onError={onError} />
            ) : (
              <EmptyState title="No jobs found" description="Try other words." />
            ))}
        </>
      )}
      {mode === 'paste' && <PasteJob onError={onError} />}
    </div>
  )
}
