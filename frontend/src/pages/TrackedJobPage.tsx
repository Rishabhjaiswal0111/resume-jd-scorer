import { ExternalLink, RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router'

import { BackLink } from '@/components/ui/back-link'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Field } from '@/components/ui/field'
import { WorkInProgress } from '@/components/ui/progress'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs } from '@/components/ui/tabs'
import { useMyResumes } from '@/features/me/api'
import { FixesPanel } from '@/features/fixes/FixesPanel'
import { MatchResult } from '@/features/me/parts'
import { PlanError } from '@/features/plans/parts'
import { usePortal } from '@/features/portal/api'
import { isWriting, usePractice } from '@/features/practice/api'
import { PracticeList } from '@/features/practice/PracticeList'
import {
  trackedBase,
  useRecheck,
  useRemoveJob,
  useSetTracker,
  useTrackedJob,
  type TrackedJobDetail,
} from '@/features/student/api'
import { ReadinessBadge, TrackerSelect } from '@/features/student/parts'
import { isNotFound } from '@/lib/api/client'

import { PortalContent } from './PortalContent'

type Tab = 'match' | 'fixes' | 'practice' | 'prep' | 'about'
const TABS: Tab[] = ['match', 'fixes', 'practice', 'prep', 'about']

function MatchTab({ job }: { job: TrackedJobDetail }) {
  const resumes = useMyResumes()
  const recheck = useRecheck(job.job_id)
  const match = job.match_detail
  const list = resumes.data ?? []
  const [picked, setPicked] = useState<string>('')
  const reading = job.job_status === 'pending' || job.job_status === 'parsing'
  if (job.job_status === 'failed')
    return <EmptyState title="We couldn’t read this job" description="Try adding it again later." />
  if (reading || !match) return <WorkInProgress title="Reading the job…" />
  const busy = match.status === 'queued' || match.status === 'scoring'
  const chosen = picked || match.resume_id || ''
  return (
    <Card>
      <CardContent className="space-y-5 pt-4 sm:pt-6">
        <MatchResult match={match} />
        {!busy && list.length > 0 && (
          <div className="flex flex-wrap items-end gap-3">
            {list.length > 1 && (
              <Field id="recheck-resume" label="Resume">
                <Select
                  className="w-full"
                  id="recheck-resume"
                  value={chosen}
                  onChange={(e) => setPicked(e.target.value)}
                >
                  {list.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.filename}
                    </option>
                  ))}
                </Select>
              </Field>
            )}
            {(match.status === 'failed' || (chosen && chosen !== match.resume_id)) && (
              <Button
                pending={recheck.isPending}
                pendingText="Sending…"
                onClick={() => recheck.mutate(chosen || null)}
              >
                <RefreshCw aria-hidden />
                {match.status === 'failed' ? 'Try again' : 'Check again'}
              </Button>
            )}
          </div>
        )}
        <PlanError error={recheck.error} />
      </CardContent>
    </Card>
  )
}

function PracticeTab({ job }: { job: TrackedJobDetail }) {
  const base = trackedBase(job.job_id)
  const scored = job.match?.status === 'scored'
  const practice = usePractice(base, scored)
  if (!scored) return <WorkInProgress title="Checking your resume…" />
  if (practice.isPending) return <Skeleton className="h-64" />
  if (practice.isError)
    return (
      <EmptyState
        title={isNotFound(practice.error) ? 'No practice for this job' : 'Couldn’t load'}
        description={isNotFound(practice.error) ? undefined : practice.error.message}
      />
    )
  const view = practice.data
  if (isWriting(view.status)) return <WorkInProgress title="Writing questions for this job…" />
  if (!view.questions.length) return <EmptyState title="No practice for this job yet" />
  return (
    <Card>
      <CardContent className="pt-4 sm:pt-6">
        <PracticeList view={view} base={base} />
      </CardContent>
    </Card>
  )
}

function PrepTab({ job }: { job: TrackedJobDetail }) {
  const base = `${trackedBase(job.job_id)}/prep`
  const portal = usePortal(base)
  if (portal.isPending) return <Skeleton className="h-64" />
  if (portal.isError)
    return <EmptyState title="No prep material yet" description={portal.error.message} />
  return <PortalContent base={base} view={portal.data} greeting={false} own />
}

/** A job the student added: their match, readiness, practice and prep. */
export function TrackedJobPage() {
  const { jobId = '' } = useParams()
  const job = useTrackedJob(jobId)
  const tracker = useSetTracker(jobId)
  const remove = useRemoveJob()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const requested = params.get('tab') as Tab | null
  const tab: Tab = requested && TABS.includes(requested) ? requested : 'match'

  if (job.isPending) return <Skeleton className="h-64" />
  if (job.isError)
    return (
      <div className="space-y-4">
        <BackLink fallback={{ to: '/my/jobs', label: 'Jobs' }} />
        <EmptyState title={isNotFound(job.error) ? 'Job not found' : 'Couldn’t load'} />
      </div>
    )
  const j = job.data
  return (
    <div className="space-y-6">
      <BackLink fallback={{ to: '/my/jobs', label: 'Jobs' }} />
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 space-y-2">
          <h1 className="text-2xl font-semibold sm:text-3xl">{j.title}</h1>
          {j.company && <p className="text-muted-foreground">{j.company}</p>}
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <ReadinessBadge job={j} />
            <span className="text-muted-foreground">{j.readiness.next_step}</span>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <TrackerSelect
            value={j.tracker_status}
            disabled={tracker.isPending}
            onChange={(s) => tracker.mutate(s)}
          />
          {j.url && (
            <a href={j.url} target="_blank" rel="noreferrer" className={buttonVariants()}>
              Apply
              <ExternalLink aria-hidden />
            </a>
          )}
        </div>
      </div>
      <Tabs<Tab>
        label="This job"
        value={tab}
        onChange={(next) => setParams(next === 'match' ? {} : { tab: next }, { replace: true })}
        tabs={[
          { value: 'match', label: 'Your match' },
          { value: 'fixes', label: 'Fixes' },
          { value: 'practice', label: 'Practice' },
          { value: 'prep', label: 'Interview prep', shortLabel: 'Prep' },
          { value: 'about', label: 'Description' },
        ]}
      />
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === 'match' && <MatchTab job={j} />}
        {tab === 'fixes' && (
          <FixesPanel base={trackedBase(j.job_id)} scored={j.match?.status === 'scored'} />
        )}
        {tab === 'practice' && <PracticeTab job={j} />}
        {tab === 'prep' && <PrepTab job={j} />}
        {tab === 'about' && (
          <Card>
            <CardContent className="space-y-4 pt-4 sm:pt-6">
              <div className="max-w-prose text-sm leading-relaxed whitespace-pre-line">
                {j.description ?? 'No description.'}
              </div>
              <Button
                variant="ghost"
                size="sm"
                pending={remove.isPending}
                pendingText="Removing…"
                onClick={() =>
                  remove.mutate(j.job_id, {
                    onSuccess: () => navigate('/my/jobs', { replace: true }),
                  })
                }
              >
                Remove from my jobs
              </Button>
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  )
}
