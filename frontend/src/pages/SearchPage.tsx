import { ListChecks, Search, UserPlus, X } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router'

import { BackLink } from '@/components/ui/back-link'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { CheckRow } from '@/components/ui/check-row'
import { EmptyState } from '@/components/ui/empty-state'
import { FilesDropzone } from '@/components/ui/files-dropzone'
import { ProgressBar } from '@/components/ui/progress'
import { Textarea } from '@/components/ui/input'
import { PageHeader } from '@/components/ui/page-header'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import {
  useAddExisting,
  useJob,
  useJobCandidates,
  useJobs,
  type JobDetail,
  type JobSummary,
} from '@/features/jobs/api'
import { useCandidates, useSearch, useUploadToDatabase } from '@/features/search/api'
import { SearchHitRow } from '@/features/search/SearchHitRow'
import { formatDate } from '@/lib/format'
import { useFromHere } from '@/lib/navigation'
import { cn } from '@/lib/utils'

/** A job's skill requirements as search keywords (location / screening items left out). */
function requirementsQuery(job: JobDetail): string {
  const words = job.requirements
    .filter(
      (r) =>
        ['must_have', 'preferred'].includes(r.operator) &&
        !r.verify_in_screening &&
        !['location', 'other'].includes(r.attribute),
    )
    .flatMap((r) => (r.values.length ? r.values : [r.name]))
  return [...new Set(words)].join(', ')
}

/**
 * Ticked people survive opening a job or candidate and coming Back (this tab only).
 * Stored with the search text, so a different search starts with nothing ticked.
 */
const SELECTION_KEY = 'search.selection'

function loadSelection(q: string): Set<string> {
  try {
    const saved: unknown = JSON.parse(sessionStorage.getItem(SELECTION_KEY) ?? 'null')
    if (
      saved &&
      typeof saved === 'object' &&
      'q' in saved &&
      saved.q === q &&
      'ids' in saved &&
      Array.isArray(saved.ids)
    )
      return new Set(saved.ids.filter((id): id is string => typeof id === 'string'))
  } catch {
    // Storage blocked or bad JSON: start with nothing ticked.
  }
  return new Set()
}

function saveSelection(q: string, ids: Set<string>) {
  try {
    sessionStorage.setItem(SELECTION_KEY, JSON.stringify({ q, ids: [...ids] }))
  } catch {
    // Storage blocked: selection just isn't remembered.
  }
}

/** A numbered step heading, so a first-time user sees the order: job → search → tick → add. */
function Step(props: { n: number; title: string; htmlFor?: string; children?: ReactNode }) {
  const Tag = props.htmlFor ? 'label' : 'h2'
  return (
    <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
      <Tag htmlFor={props.htmlFor} className="flex items-center gap-2 text-sm font-medium">
        <span className="grid size-5 shrink-0 place-items-center rounded-full bg-primary text-xs text-primary-foreground">
          {props.n}
        </span>
        {props.title}
      </Tag>
      {props.children}
    </div>
  )
}

function JobSelect(props: {
  id?: string
  jobs: JobSummary[] | undefined
  value: string
  onChange: (jobId: string) => void
  className?: string
}) {
  return (
    <Select
      id={props.id}
      aria-label="Job to add candidates to"
      value={props.value}
      onChange={(e) => props.onChange(e.target.value)}
      className={props.className}
    >
      <option value="">Choose a job…</option>
      {props.jobs?.map((j) => (
        <option key={j.id} value={j.id}>
          {j.title}
        </option>
      ))}
    </Select>
  )
}

function UploadToDatabase() {
  const upload = useUploadToDatabase()
  return (
    <div className="space-y-2">
      <FilesDropzone
        label="Add resumes to your database"
        hint="PDFs · they become searchable at once, without scoring"
        accept="application/pdf,.pdf"
        onFiles={(files) => upload.mutate(files)}
        disabled={upload.isPending}
        compact
      />
      <div aria-live="polite" className="text-sm">
        {upload.isPending && (
          <div className="space-y-2 text-muted-foreground">
            <p>Uploading and reading the resumes…</p>
            <ProgressBar label="Uploading resumes" />
          </div>
        )}
        {upload.data && !upload.isPending && (
          <>
            {upload.data.added.length > 0 && (
              <p className="text-muted-foreground">
                Added {upload.data.added.length} to your database.
              </p>
            )}
            {upload.data.errors.map((e) => (
              <p key={e.filename} role="alert" className="text-destructive">
                {e.filename}: {e.message}
              </p>
            ))}
          </>
        )}
      </div>
    </div>
  )
}

function AllCandidates(props: {
  heading: ReactNode
  selected: Set<string>
  onToggle: (id: string) => void
  onJob: Set<string>
}) {
  const all = useCandidates()
  if (all.isPending) return <Skeleton className="h-40" />
  if (all.isError)
    return (
      <p role="alert" className="text-sm text-destructive">
        {all.error.message}
      </p>
    )
  if (all.data.length === 0)
    return (
      <EmptyState
        title="Your database is empty"
        description="Resumes you upload to jobs, or below, are kept here and searchable."
      />
    )
  return (
    <section className="space-y-3">
      {props.heading}
      <Card>
        <ul className="divide-y">
          {all.data.map((c) => (
            <CheckRow
              key={c.id}
              checked={props.selected.has(c.id)}
              onToggle={() => props.onToggle(c.id)}
              label={`Select ${c.name}`}
              locked={props.onJob.has(c.id) ? 'Already on this job' : undefined}
            >
              <div className="flex items-center gap-3">
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium">{c.name}</p>
                  <p className="truncate text-sm text-muted-foreground">
                    {c.headline ?? c.filename}
                  </p>
                </div>
                <span className="hidden text-xs text-muted-foreground sm:block">
                  Added {formatDate(c.created_at)}
                </span>
              </div>
            </CheckRow>
          ))}
        </ul>
      </Card>
    </section>
  )
}

export function SearchPage() {
  const [params, setParams] = useSearchParams()
  const q = params.get('q') ?? ''
  const jobId = params.get('job') ?? ''
  const [draft, setDraft] = useState(q)
  const location = useLocation()
  const [selected, setSelected] = useState<Set<string>>(() => loadSelection(q))
  const search = useSearch(q)
  const jobs = useJobs()
  const job = useJob(jobId)
  const jobCandidates = useJobCandidates(jobId)
  const targetJob = jobId ? job.data : undefined
  const add = useAddExisting()

  const fromHere = useFromHere(q ? 'Search results' : 'Search')
  const lastQ = useRef(q)

  useEffect(() => setDraft(q), [q])
  useEffect(() => {
    // A new search starts with nothing ticked (but a remount, e.g. Back, keeps the ticks).
    if (lastQ.current === q) return
    lastQ.current = q
    setSelected(new Set())
  }, [q])
  useEffect(() => saveSelection(q, selected), [q, selected])

  function update(next: { q?: string; job?: string }) {
    const merged = { q, job: jobId, ...next }
    const out = new URLSearchParams()
    if (merged.q.trim()) out.set('q', merged.q.trim())
    if (merged.job) out.set('job', merged.job)
    // Keep the link state, so the back link (e.g. to the job) survives new searches.
    setParams(out, { replace: next.q === undefined, state: location.state })
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    update({ q: draft })
  }

  function toggle(id: string) {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const hits = search.data?.hits ?? []
  // Who is already on the chosen job: those rows show as done instead of a checkbox.
  const onJob = new Set<string>(
    jobId ? (jobCandidates.data ?? []).map((item) => item.candidate.id) : [],
  )
  const toAdd = [...selected].filter((id) => !onJob.has(id))
  const listHeading = (
    <Step n={3} title="Tick the people to add">
      <span className="text-sm text-muted-foreground">
        {q
          ? 'from the search results'
          : 'from everyone in your database, or search above to narrow it'}
      </span>
    </Step>
  )

  return (
    <div className="space-y-6 pb-36 sm:pb-24">
      <BackLink />
      <PageHeader
        title="Search candidates"
        description="Find people already in your database and add them to a job, where they're scored against it."
      />
      <Card>
        <CardContent className="space-y-5 pt-4 sm:pt-6">
          <div className="space-y-2">
            <Step n={1} title="Choose the job to add people to" htmlFor="target-job" />
            <div className="flex flex-wrap items-center gap-2">
              <JobSelect
                id="target-job"
                jobs={jobs.data}
                value={jobId}
                onChange={(id) => update({ job: id })}
                className="min-w-0 flex-1 sm:max-w-sm"
              />
              {jobId && (
                <Link
                  to={`/jobs/${jobId}`}
                  state={fromHere}
                  className="text-sm font-medium text-primary"
                >
                  Open job
                </Link>
              )}
            </div>
          </div>

          <form onSubmit={submit} className="space-y-2">
            <Step n={2} title="Search (optional)" htmlFor="search-text" />
            <Textarea
              id="search-text"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  update({ q: draft })
                }
              }}
              placeholder="Keywords like React TypeScript accessibility, or paste a whole job description"
              rows={3}
            />
            <div className="flex flex-wrap items-center gap-2">
              {targetJob && targetJob.requirements.length > 0 && (
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => {
                    const query = requirementsQuery(targetJob)
                    setDraft(query)
                    update({ q: query })
                  }}
                >
                  <ListChecks aria-hidden />
                  Use job&apos;s requirements
                </Button>
              )}
              <div className="ml-auto flex items-center gap-2">
                {q && (
                  <Button type="button" variant="ghost" onClick={() => update({ q: '' })}>
                    <X aria-hidden />
                    Clear search
                  </Button>
                )}
                <Button type="submit" disabled={!draft.trim()}>
                  <Search aria-hidden />
                  Search
                </Button>
              </div>
            </div>
          </form>
        </CardContent>
      </Card>

      {!q && (
        <AllCandidates heading={listHeading} selected={selected} onToggle={toggle} onJob={onJob} />
      )}

      {q && search.isPending && <Skeleton className="h-64" />}
      {q && search.isError && (
        <p role="alert" className="text-sm text-destructive">
          {search.error.message}
        </p>
      )}
      {q && search.data && (
        <section className="space-y-3" aria-label="Search results">
          {listHeading}
          <p className="text-sm text-muted-foreground" aria-live="polite">
            {hits.length === 0
              ? `No resumes in your database (${search.data.total_candidates}) contain these terms.`
              : `${hits.length} of ${search.data.total_candidates} resumes match, closest first.`}
          </p>
          {hits.length > 0 && (
            <Card>
              <ul className="divide-y">
                {hits.map((hit) => (
                  <SearchHitRow
                    key={hit.candidate.id}
                    hit={hit}
                    selected={selected.has(hit.candidate.id)}
                    onToggle={() => toggle(hit.candidate.id)}
                    locked={onJob.has(hit.candidate.id) ? 'Already on this job' : undefined}
                    linkState={fromHere}
                  />
                ))}
              </ul>
            </Card>
          )}
        </section>
      )}

      {!q && <UploadToDatabase />}

      {(selected.size > 0 || add.isSuccess || add.isError) && (
        <div className="fixed inset-x-0 bottom-0 z-10 border-t bg-card/95 backdrop-blur">
          <div
            className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-3 gap-y-2 px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]"
            aria-live="polite"
          >
            {add.isSuccess && selected.size === 0 ? (
              <>
                <p className="flex-1 text-sm">
                  Added {add.data.length} to {targetJob?.title ?? 'the job'}; scoring has started.{' '}
                  <Link
                    to={`/jobs/${add.variables.jobId}`}
                    state={fromHere}
                    className="font-medium text-primary"
                  >
                    View job
                  </Link>
                </p>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label="Dismiss"
                  onClick={() => add.reset()}
                >
                  <X aria-hidden />
                </Button>
              </>
            ) : (
              <>
                {/* Phones: "N selected · Clear" on one row, job + Add on the next. */}
                <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1">
                  <p className="text-sm font-medium">{selected.size} selected</p>
                  {jobId && toAdd.length < selected.size && (
                    <span className="text-xs text-muted-foreground">
                      {selected.size - toAdd.length} already on this job
                    </span>
                  )}
                  <Button
                    variant="ghost"
                    size="sm"
                    className="ml-auto sm:ml-0"
                    onClick={() => setSelected(new Set())}
                  >
                    Clear
                  </Button>
                </div>
                {add.isError && (
                  <p role="alert" className="w-full text-sm text-destructive sm:order-last">
                    {add.error.message}
                  </p>
                )}
                <div className="flex w-full min-w-0 items-center gap-2 sm:w-auto">
                  {!jobId && (
                    // No job yet: pick it right here instead of scrolling back to step 1.
                    <JobSelect
                      jobs={jobs.data}
                      value={jobId}
                      onChange={(id) => update({ job: id })}
                      className="min-w-0 flex-1 sm:w-56 sm:flex-none"
                    />
                  )}
                  <Button
                    className={cn(
                      'h-10 sm:h-9 sm:flex-none',
                      jobId ? 'min-w-0 flex-1' : 'shrink-0',
                    )}
                    disabled={!jobId || toAdd.length === 0}
                    pending={add.isPending}
                    pendingText="Adding…"
                    onClick={() =>
                      add.mutate(
                        { jobId, candidateIds: toAdd },
                        { onSuccess: () => setSelected(new Set()) },
                      )
                    }
                  >
                    <UserPlus aria-hidden />
                    <span className="min-w-0 truncate sm:max-w-56">
                      {`Add ${toAdd.length} to ${targetJob?.title ?? 'job'}`}
                    </span>
                  </Button>
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
