import { Archive, Plus, RotateCcw, Search, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router'

import { fitLabel } from '@/components/score/score-band'
import { useScoreDisplay } from '@/components/score/score-display'
import { BackLink } from '@/components/ui/back-link'
import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { DocumentPreview } from '@/components/ui/document-preview'
import { EmptyState } from '@/components/ui/empty-state'
import { WorkInProgress } from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'
import { Stat } from '@/components/ui/stat'
import { SegmentedControl } from '@/components/ui/segmented-control'
import { Tabs } from '@/components/ui/tabs'
import { JobEngagementCard } from '@/features/engagement/JobEngagementCard'
import { AddResumes } from '@/features/jobs/AddResumes'
import {
  jobDocumentUrl,
  useDeleteJob,
  useJob,
  useJobCandidates,
  useRetryJob,
  type JobDetail,
} from '@/features/jobs/api'
import { CandidateList } from '@/features/jobs/CandidateList'
import { Requirements } from '@/features/jobs/Requirements'
import { JobStatusBadge } from '@/features/jobs/StatusBadge'
import { usePublish } from '@/features/openings/api'
import { TeamPracticeCard } from '@/features/practice/TeamPracticeCard'
import { PrepPanel } from '@/features/prep/PrepPanel'
import { isNotFound } from '@/lib/api/client'
import { formatDate } from '@/lib/format'
import { useFromHere } from '@/lib/navigation'

type Tab = 'candidates' | 'description' | 'prep'

/**
 * Published = on the candidates' list and in Jobs. Archive takes it off both (its
 * candidates and scores are kept); publishing again brings it back. Only an archived
 * job can be deleted, so Jobs and the candidates' list never disagree.
 */
function PublishControls({ job }: { job: JobDetail }) {
  const publish = usePublish()
  const remove = useDeleteJob()
  const navigate = useNavigate()
  const openingId = job.opening_id
  if (job.published && openingId)
    return (
      <Button
        variant="ghost"
        pending={publish.isPending}
        pendingText="Archiving…"
        onClick={() => {
          if (
            window.confirm(
              `Archive "${job.title}"? Candidates stop seeing it. Its candidates and scores are kept.`,
            )
          )
            publish.mutate({ openingId, publish: false })
        }}
      >
        <Archive aria-hidden />
        Archive
      </Button>
    )
  return (
    <>
      {openingId && (
        <Button
          pending={publish.isPending}
          pendingText="Publishing…"
          onClick={() => publish.mutate({ openingId, publish: true })}
        >
          <Plus aria-hidden />
          Publish
        </Button>
      )}
      <Button
        variant="ghost"
        aria-label="Delete job"
        title="Delete job"
        pending={remove.isPending}
        onClick={() => {
          if (
            window.confirm(
              `Delete "${job.title}"? Its scores go too; the candidates stay in your database.`,
            )
          )
            // Replace: Back must not land on the deleted job's "not found" page.
            remove.mutate(job.id, { onSuccess: () => navigate('/jobs', { replace: true }) })
        }}
      >
        <Trash2 aria-hidden />
      </Button>
      {publish.isError && (
        <p role="alert" className="basis-full text-sm text-destructive">
          {publish.error.message}
        </p>
      )}
    </>
  )
}
const TABS: Tab[] = ['candidates', 'description', 'prep']

function JobState({ job }: { job: JobDetail }) {
  const retry = useRetryJob(job.id)
  if (job.status === 'pending' || job.status === 'parsing')
    return (
      <WorkInProgress
        title="Reading the job description…"
        detail="Candidates you add now are scored as soon as it’s ready."
      />
    )
  if (job.status === 'failed')
    return (
      <div
        role="alert"
        className="flex flex-wrap items-center gap-3 rounded-lg bg-destructive/10 px-4 py-3 text-sm text-destructive"
      >
        <span className="flex-1">Couldn&apos;t read this job description: {job.error_message}</span>
        {job.error_code !== 'RUBRIC_EMPTY' && (
          <Button
            size="sm"
            variant="outline"
            onClick={() => retry.mutate()}
            pending={retry.isPending}
            pendingText="Retrying…"
          >
            <RotateCcw aria-hidden />
            Retry
          </Button>
        )}
      </div>
    )
  return null
}

type Order = 'fit' | 'prep'

function CandidatesPanel({ job }: { job: JobDetail }) {
  const candidates = useJobCandidates(job.id)
  const fromHere = useFromHere(job.title)
  const [order, setOrder] = useState<Order>('fit')
  const items = candidates.data ?? []
  // Sorting by prep activity only makes sense once someone has a link.
  const anyPrep = items.some((i) => i.engagement?.invited || i.engagement?.visits)
  const shown =
    anyPrep && order === 'prep'
      ? [...items].sort(
          (a, b) =>
            (b.engagement?.active_seconds ?? 0) - (a.engagement?.active_seconds ?? 0) ||
            Number(Boolean(b.engagement?.invited)) - Number(Boolean(a.engagement?.invited)),
        )
      : items
  return (
    <div className="space-y-4">
      <AddResumes jobId={job.id} />
      {candidates.isPending && <Skeleton className="h-40" />}
      {candidates.isError && (
        <p role="alert" className="text-sm text-destructive">
          Couldn&apos;t load candidates: {candidates.error.message}
        </p>
      )}
      {candidates.isSuccess &&
        (candidates.data.length === 0 ? (
          <EmptyState
            title="No candidates yet"
            description="Drop resumes above, or use Find in database."
          />
        ) : (
          <div className="space-y-3">
            {anyPrep && (
              <div className="flex items-center justify-end gap-2 text-xs text-muted-foreground">
                <span>Sort by</span>
                <SegmentedControl<Order>
                  label="Sort candidates by"
                  value={order}
                  onChange={setOrder}
                  options={[
                    { value: 'fit', label: 'Best fit' },
                    { value: 'prep', label: 'Prep activity' },
                  ]}
                />
              </div>
            )}
            <CandidateList items={shown} jobId={job.id} linkState={fromHere} />
          </div>
        ))}
    </div>
  )
}

export function JobPage() {
  const { jobId = '' } = useParams()
  const job = useJob(jobId)
  const location = useLocation()
  // The tab lives in the URL (replace, not push), so Back from a candidate returns to it.
  const [params, setParams] = useSearchParams()
  const requested = params.get('tab') as Tab | null
  const tab: Tab = requested && TABS.includes(requested) ? requested : 'candidates'
  const fromHere = useFromHere(job.data?.title ?? 'Job')
  const { showNumbers } = useScoreDisplay()

  function setTab(next: Tab) {
    const out = new URLSearchParams(params)
    if (next === 'candidates') out.delete('tab')
    else out.set('tab', next)
    setParams(out, { replace: true, state: location.state })
  }

  if (job.isPending)
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-2/3" />
        <Skeleton className="h-24" />
        <Skeleton className="h-64" />
      </div>
    )
  if (job.isError)
    return (
      <EmptyState
        title={isNotFound(job.error) ? 'Job not found' : "Couldn't load this job"}
        description={isNotFound(job.error) ? undefined : job.error.message}
        action={
          <Link to="/jobs" className={buttonVariants({ variant: 'outline' })}>
            All jobs
          </Link>
        }
      />
    )

  const data = job.data
  const { counts } = data
  return (
    <div className="space-y-6">
      <BackLink fallback={{ to: '/jobs', label: 'All jobs' }} />
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 space-y-2">
          <h1 className="text-2xl font-semibold sm:text-3xl">{data.title}</h1>
          <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            <JobStatusBadge status={data.status} />
            <Badge tone="outline">{data.source === 'pdf' ? 'PDF' : 'Pasted text'}</Badge>
            <span>Added {formatDate(data.created_at)}</span>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link
            to={`/search?job=${data.id}`}
            state={fromHere}
            className={buttonVariants({ variant: 'outline' })}
          >
            <Search aria-hidden />
            Find in database
          </Link>
          <PublishControls job={data} />
        </div>
      </div>
      {!data.published && (
        <p
          role="status"
          className="flex items-center gap-2 rounded-lg bg-muted px-4 py-3 text-sm text-muted-foreground"
        >
          <Archive className="size-4 shrink-0" aria-hidden />
          {data.opening_id
            ? 'Archived: candidates don’t see this job.'
            : 'Archived: added before every job came from an opening.'}
        </p>
      )}
      <JobState job={data} />
      {counts.in_progress > 0 && (
        <WorkInProgress
          title="Scoring resumes…"
          value={counts.scored}
          max={counts.scored + counts.in_progress}
          count={`${counts.scored} of ${counts.scored + counts.in_progress} scored`}
          detail="Scores appear in the list as each one finishes; you can leave this page."
        />
      )}
      <Card>
        <CardContent className="pt-4 sm:pt-6">
          <dl className="grid grid-cols-4 gap-3 sm:gap-4">
            <Stat label="Candidates" value={counts.total} />
            <Stat label="Scored" value={counts.scored} />
            <Stat label="Strong fits" value={counts.strong} />
            {showNumbers ? (
              <Stat label="Best score" value={data.best_score ?? '–'} />
            ) : (
              <Stat label="Best fit" value={fitLabel(data.best_score, data.best_verdict) ?? '–'} />
            )}
          </dl>
        </CardContent>
      </Card>
      <Tabs
        label="Job sections"
        value={tab}
        onChange={setTab}
        tabs={[
          { value: 'candidates', label: 'Candidates', count: counts.total },
          { value: 'description', label: 'Job description', shortLabel: 'Description' },
          { value: 'prep', label: 'Interview prep', shortLabel: 'Prep' },
        ]}
      />
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === 'candidates' ? (
          <CandidatesPanel job={data} />
        ) : tab === 'prep' ? (
          <div className="space-y-6">
            {/* Who used their links first: the material itself is long. */}
            <JobEngagementCard jobId={data.id} />
            {data.status === 'ready' && <TeamPracticeCard jobId={data.id} />}
            <PrepPanel job={data} />
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            {data.requirements.length > 0 ? (
              <Requirements job={data} />
            ) : (
              <EmptyState
                title="Requirements not read yet"
                description="Shown once the job description is read."
              />
            )}
            <Card>
              <CardContent className="pt-4 sm:pt-6">
                <DocumentPreview
                  title="Job description"
                  src={jobDocumentUrl(data.id)}
                  isPdf={data.source === 'pdf'}
                  text={data.jd_text}
                />
              </CardContent>
            </Card>
          </div>
        )}
      </div>
    </div>
  )
}
