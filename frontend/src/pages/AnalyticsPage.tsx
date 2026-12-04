import { ChevronRight } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import { ScoreRing } from '@/components/score/score-ring'
import { VerdictBadge } from '@/components/score/verdict-badge'
import { buttonVariants } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Input } from '@/components/ui/input'
import { PageHeader } from '@/components/ui/page-header'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Stat } from '@/components/ui/stat'
import { Tabs } from '@/components/ui/tabs'
import {
  useTeamAnalytics,
  type CandidateRow,
  type JobRow,
  type ProgramRow,
  type TeamAnalytics,
} from '@/features/analytics/api'
import { ProgramTable } from '@/features/analytics/ProgramTable'
import { ActionList, PrepStateBadge } from '@/features/analytics/parts'
import { formatAgo, formatSeconds } from '@/lib/format'
import { useFromHere, type NavState } from '@/lib/navigation'

type View = 'candidates' | 'programs' | 'jobs'
const VIEWS: View[] = ['candidates', 'programs', 'jobs']
type Sort = 'match' | 'activity' | 'recent' | 'name'

const SORTS: Record<Sort, (a: CandidateRow, b: CandidateRow) => number> = {
  match: (a, b) => Number(b.best_score ?? -1) - Number(a.best_score ?? -1),
  activity: (a, b) => b.active_seconds - a.active_seconds,
  recent: (a, b) => (b.last_active_at ?? '').localeCompare(a.last_active_at ?? ''),
  name: (a, b) => a.name.localeCompare(b.name),
}

function Totals({ t }: { t: TeamAnalytics['totals'] }) {
  return (
    <Card>
      <CardContent className="pt-4 sm:pt-6">
        <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <Stat label="Candidates" value={t.candidate_accounts} />
          <Stat label="Matches checked" value={t.applications} />
          <Stat label="Good matches" value={t.good_fits} />
          <Stat label="Opened prep" value={`${t.prep_opened} of ${t.applications}`} />
        </dl>
      </CardContent>
    </Card>
  )
}

function Prep({ c }: { c: CandidateRow }) {
  if (!c.visits) return <span className="text-muted-foreground">Not opened</span>
  return (
    <span>
      {formatSeconds(c.active_seconds)} · {c.videos} video{c.videos === 1 ? '' : 's'} · {c.articles}{' '}
      article{c.articles === 1 ? '' : 's'}
    </span>
  )
}

function CandidatesView({
  rows,
  programs,
  program,
  setProgram,
  linkState,
}: {
  rows: CandidateRow[]
  programs: ProgramRow[]
  /** A programme id, "none" (without one) or "" (all): kept in the URL. */
  program: string
  setProgram: (program: string) => void
  linkState: NavState
}) {
  const [q, setQ] = useState('')
  const [sort, setSort] = useState<Sort>('match')
  const shown = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean)
    return rows
      .filter(
        (c) =>
          (!program || (c.program_id ?? 'none') === program) &&
          words.every((w) => `${c.name} ${c.email} ${c.program ?? ''}`.toLowerCase().includes(w)),
      )
      .sort(SORTS[sort])
  }, [rows, q, program, sort])

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <Input
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search"
          aria-label="Search candidates"
          className="min-w-0 flex-1"
        />
        {programs.length > 0 && (
          <Select
            aria-label="Programme"
            value={program}
            onChange={(e) => setProgram(e.target.value)}
            className="w-full sm:w-56"
          >
            <option value="">All programmes</option>
            {programs.map((p) => (
              <option key={p.program_id ?? 'none'} value={p.program_id ?? 'none'}>
                {p.name}
              </option>
            ))}
          </Select>
        )}
        <Select
          aria-label="Sort"
          value={sort}
          onChange={(e) => setSort(e.target.value as Sort)}
          className="w-full sm:w-48"
        >
          <option value="match">Best match</option>
          <option value="activity">Most prep time</option>
          <option value="recent">Recently active</option>
          <option value="name">Name A–Z</option>
        </Select>
      </div>
      {shown.length === 0 ? (
        <EmptyState title="No candidates match" description="Try other words." />
      ) : (
        <Card>
          <ul className="divide-y">
            {shown.map((c) => (
              <li key={c.user_id}>
                <Link
                  to={`/analytics/candidates/${c.user_id}`}
                  state={linkState}
                  className="group flex flex-col gap-3 px-4 py-3 hover:bg-muted/40 md:flex-row md:items-center md:gap-4"
                >
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <p className="font-medium group-hover:text-primary">{c.name}</p>
                    <p className="truncate text-sm text-muted-foreground">
                      {c.email}
                      {c.program ? ` · ${c.program}` : ''}
                    </p>
                  </div>
                  <div className="flex items-center gap-2 md:w-64">
                    {c.best_score ? (
                      <>
                        <ScoreRing score={c.best_score} verdict={c.best_verdict} size="sm" />
                        <span className="min-w-0 text-sm">
                          <VerdictBadge verdict={c.best_verdict} />
                          <span className="block truncate text-xs text-muted-foreground">
                            {c.best_job} · {c.applications} job{c.applications === 1 ? '' : 's'}
                          </span>
                        </span>
                      </>
                    ) : (
                      <span className="text-sm text-muted-foreground">
                        {c.resumes
                          ? c.applications
                            ? 'Checking…'
                            : 'No match checked yet'
                          : 'No resume yet'}
                      </span>
                    )}
                  </div>
                  <div className="text-sm md:w-64">
                    <Prep c={c} />
                    <span className="block text-xs text-muted-foreground">
                      {c.last_active_at
                        ? `Last active ${formatAgo(c.last_active_at)}`
                        : `Joined ${formatAgo(c.signed_up_at)}`}
                    </span>
                  </div>
                  <ChevronRight
                    className="hidden size-4 text-muted-foreground md:block"
                    aria-hidden
                  />
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  )
}

function JobsView({ rows, linkState }: { rows: JobRow[]; linkState: NavState }) {
  const [onlyApplied, setOnlyApplied] = useState(true)
  const shown = rows.filter((j) => !onlyApplied || j.applied > 0)
  return (
    <div className="space-y-3">
      <label className="flex items-center gap-2 text-sm text-muted-foreground">
        <input
          type="checkbox"
          className="size-4 accent-primary"
          checked={onlyApplied}
          onChange={(e) => setOnlyApplied(e.target.checked)}
        />
        Only jobs candidates applied to
      </label>
      {shown.length === 0 ? (
        <EmptyState
          title="No jobs here yet"
          description="Jobs appear once candidates check their match."
        />
      ) : (
        <Card>
          <ul className="divide-y">
            {shown.map((j) => {
              const body = (
                <>
                  <div className="min-w-0 flex-1 space-y-1">
                    <p className="font-medium">{j.title}</p>
                    <p className="text-sm text-muted-foreground">
                      {j.company ? `${j.company} · ` : ''}
                      {j.mine ? 'Your job' : `${j.owner}'s job`}
                    </p>
                    <PrepStateBadge state={j.prep_state} />
                  </div>
                  <dl className="grid grid-cols-3 gap-3 text-sm md:w-[26rem]">
                    <Stat
                      label="Applied"
                      value={`${j.applied}${j.candidates > j.applied ? ` (+${j.candidates - j.applied})` : ''}`}
                    />
                    <Stat
                      label="Avg · best"
                      value={j.avg_score ? `${j.avg_score} · ${j.best_score}` : '–'}
                    />
                    <Stat label="Good matches" value={j.good_fits} />
                    <Stat label="Opened prep" value={j.opened} />
                    <Stat label="Watched or read" value={j.engaged} />
                    <Stat label="Reports" value={j.open_reports} />
                  </dl>
                </>
              )
              return (
                <li key={j.job_id}>
                  <Link
                    to={`/analytics/jobs/${j.job_id}`}
                    state={linkState}
                    className="flex flex-col gap-3 px-4 py-3 hover:bg-muted/40 md:flex-row md:items-center md:gap-4"
                  >
                    {body}
                  </Link>
                </li>
              )
            })}
          </ul>
        </Card>
      )}
    </div>
  )
}

/** The team's analytics: what to do now, then the numbers, every candidate and job. */
export function AnalyticsPage() {
  const data = useTeamAnalytics()
  const [params, setParams] = useSearchParams()
  const asked = params.get('view') as View | null
  const view: View = asked && VIEWS.includes(asked) ? asked : 'candidates'
  const program = params.get('program') ?? ''
  function go(next: View, programId = '') {
    const p: Record<string, string> = {}
    if (next !== 'candidates') p.view = next
    if (programId) p.program = programId
    setParams(p, { replace: true })
  }
  const linkState = useFromHere('Analytics')

  return (
    <div className="space-y-6">
      <PageHeader title="Analytics" />
      {data.isPending && <Skeleton className="h-64" />}
      {data.isError && (
        <p role="alert" className="text-sm text-destructive">
          Couldn&apos;t load analytics: {data.error.message}
        </p>
      )}
      {data.data && (
        <>
          <section className="space-y-3" aria-labelledby="actions-heading">
            <h2 id="actions-heading" className="text-lg font-semibold">
              To do
            </h2>
            <ActionList actions={data.data.actions} linkState={linkState} />
          </section>
          <Totals t={data.data.totals} />
          <Tabs<View>
            label="Analytics view"
            value={view}
            onChange={(v) => go(v)}
            tabs={[
              { value: 'candidates', label: 'Candidates', count: data.data.candidates.length },
              {
                value: 'programs',
                label: 'Programmes',
                count: data.data.programs.filter((p) => p.program_id).length,
              },
              {
                value: 'jobs',
                label: 'Jobs',
                count: data.data.jobs.filter((j) => j.applied > 0).length,
              },
            ]}
          />
          <div role="tabpanel" id={`panel-${view}`} aria-labelledby={`tab-${view}`}>
            {view === 'candidates' ? (
              <CandidatesView
                rows={data.data.candidates}
                programs={data.data.programs}
                program={program}
                setProgram={(p) => go('candidates', p)}
                linkState={linkState}
              />
            ) : view === 'programs' ? (
              <div className="space-y-3">
                <div className="flex justify-end">
                  <Link
                    to="/programs"
                    className={buttonVariants({ size: 'sm', variant: 'outline' })}
                  >
                    Manage programmes
                  </Link>
                </div>
                {data.data.programs.length ? (
                  <ProgramTable
                    rows={data.data.programs}
                    people="students"
                    onSelect={(id) => go('candidates', id ?? 'none')}
                  />
                ) : (
                  <EmptyState title="No programmes yet" />
                )}
              </div>
            ) : (
              <JobsView rows={data.data.jobs} linkState={linkState} />
            )}
          </div>
        </>
      )}
    </div>
  )
}
