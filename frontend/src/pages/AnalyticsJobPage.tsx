import { ArrowRight, ChevronRight } from 'lucide-react'
import { useMemo } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'

import { ScoreRing } from '@/components/score/score-ring'
import { VerdictBadge } from '@/components/score/verdict-badge'
import { BackLink } from '@/components/ui/back-link'
import { buttonVariants } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Skeleton } from '@/components/ui/skeleton'
import { Stat } from '@/components/ui/stat'
import { useJobAnalytics, type JobApplicant } from '@/features/analytics/api'
import { PrepStateBadge } from '@/features/analytics/parts'
import { ProgramTable } from '@/features/analytics/ProgramTable'
import { isNotFound } from '@/lib/api/client'
import { formatAgo, formatSeconds } from '@/lib/format'
import { useFromHere } from '@/lib/navigation'

function PrepLine({ a }: { a: JobApplicant }) {
  const e = a.engagement
  const practised =
    e.practice_total && e.practised ? `Practised ${e.practised} of ${e.practice_total}` : null
  if (!e.visits)
    return practised ? (
      <span>{practised}</span>
    ) : (
      <span className="text-muted-foreground">Prep not opened</span>
    )
  return (
    <span>
      {formatSeconds(e.active_seconds)} · {e.videos_watched} video
      {e.videos_watched === 1 ? '' : 's'} · {e.articles_opened} article
      {e.articles_opened === 1 ? '' : 's'}
      {practised && ` · ${practised}`}
      {e.last_active_at && (
        <span className="text-muted-foreground"> · {formatAgo(e.last_active_at)}</span>
      )}
    </span>
  )
}

/** One job's students by programme (who matched, who prepared); a programme narrows
 * the list of applicants below; an applicant opens their profile. */
export function AnalyticsJobPage() {
  const { jobId = '' } = useParams()
  const data = useJobAnalytics(jobId)
  const [params, setParams] = useSearchParams()
  const program = params.get('program') ?? ''
  const linkState = useFromHere('Job analytics')
  const shown = useMemo(
    () =>
      (data.data?.applicants ?? []).filter((a) => !program || (a.program_id ?? 'none') === program),
    [data.data, program],
  )
  const back = <BackLink fallback={{ to: '/analytics?view=jobs', label: 'Analytics' }} />

  if (data.isPending) return <Skeleton className="h-64" />
  if (data.isError)
    return (
      <div className="space-y-4">
        {back}
        <EmptyState
          title={isNotFound(data.error) ? 'Job not found' : 'Couldn’t load'}
          description={data.error.message}
        />
      </div>
    )
  const { job, programs } = data.data
  const picked = programs.find((p) => (p.program_id ?? 'none') === program)
  // Students only (team uploads aren't in these numbers).
  const applied = programs.reduce((n, p) => n + p.applications, 0)
  const opened = programs.reduce((n, p) => n + p.opened, 0)
  return (
    <div className="space-y-6">
      {back}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="space-y-1.5">
          <h1 className="text-2xl font-semibold sm:text-3xl">{job.title}</h1>
          <p className="text-muted-foreground">
            {job.company ? `${job.company} · ` : ''}
            {job.mine ? 'Your job' : `${job.owner}'s job`}
          </p>
          <PrepStateBadge state={job.prep_state} />
        </div>
        {job.mine && (
          <Link
            to={`/jobs/${job.job_id}`}
            state={linkState}
            className={buttonVariants({ variant: 'outline', className: 'shrink-0' })}
          >
            Open job
            <ArrowRight aria-hidden />
          </Link>
        )}
      </div>
      <Card>
        <CardContent className="pt-4 sm:pt-6">
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Stat label="Applied" value={applied} />
            <Stat label="Good matches" value={job.good_fits} />
            <Stat label="Average match" value={job.avg_score ?? '–'} />
            <Stat label="Opened prep" value={applied ? `${opened} of ${applied}` : '–'} />
          </dl>
        </CardContent>
      </Card>

      {programs.length === 0 ? (
        <EmptyState title="No applications yet" />
      ) : (
        <>
          <section className="space-y-3">
            <h2 className="text-lg font-semibold">By programme</h2>
            <ProgramTable
              rows={programs}
              people="applied"
              selected={program || null}
              onSelect={(id) => {
                const key = id ?? 'none'
                setParams(key === program ? {} : { program: key }, { replace: true })
              }}
            />
          </section>
          <section className="space-y-3">
            <div className="flex items-center justify-between gap-3">
              <h2 className="text-lg font-semibold">
                {picked ? picked.name : 'Everyone'}{' '}
                <span className="text-sm font-normal text-muted-foreground">{shown.length}</span>
              </h2>
              {picked && (
                <button
                  type="button"
                  className="text-sm text-primary hover:underline"
                  onClick={() => setParams({}, { replace: true })}
                >
                  Show everyone
                </button>
              )}
            </div>
            <Card>
              <ul className="divide-y">
                {shown.map((a) => (
                  <li key={a.job_candidate_id}>
                    <Link
                      to={`/analytics/candidates/${a.user_id}`}
                      state={linkState}
                      className="flex flex-col gap-2 px-4 py-3 text-sm hover:bg-muted/40 md:flex-row md:items-center md:gap-4"
                    >
                      <div className="min-w-0 flex-1">
                        <p className="font-medium">{a.name}</p>
                        <p className="truncate text-xs text-muted-foreground">
                          {a.program ?? 'No programme'} · {a.email}
                        </p>
                      </div>
                      <div className="flex items-center gap-2 md:w-48">
                        {a.score ? (
                          <>
                            <ScoreRing score={a.score} verdict={a.verdict} size="sm" />
                            <VerdictBadge verdict={a.verdict} />
                          </>
                        ) : (
                          <span className="text-muted-foreground">
                            {a.status === 'failed' ? 'Check failed' : 'Checking…'}
                          </span>
                        )}
                      </div>
                      <div className="md:w-64">
                        <PrepLine a={a} />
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
          </section>
        </>
      )}
    </div>
  )
}
