import { ExternalLink, Search } from 'lucide-react'
import { useState } from 'react'
import { useParams, useSearchParams } from 'react-router'

import { BackLink } from '@/components/ui/back-link'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Field } from '@/components/ui/field'
import { FilesDropzone } from '@/components/ui/files-dropzone'
import { WorkInProgress } from '@/components/ui/progress'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs } from '@/components/ui/tabs'
import {
  isChecking,
  useAddResume,
  useCheckMatch,
  useMyJob,
  useMyResumes,
  type MyJobDetail,
} from '@/features/me/api'
import { FixesPanel } from '@/features/fixes/FixesPanel'
import { MatchResult, ResumesCard } from '@/features/me/parts'
import { closedText } from '@/features/openings/opening-fields'
import { OpeningDates, OUTSIDE } from '@/features/openings/parts'
import { accountPortal, usePortal } from '@/features/portal/api'
import { isWriting, publishedBase, usePractice } from '@/features/practice/api'
import { PracticeList } from '@/features/practice/PracticeList'
import { PortalContent } from './PortalContent'
import { isNotFound } from '@/lib/api/client'

type Tab = 'match' | 'fixes' | 'practice' | 'prep' | 'about'
const TABS: Tab[] = ['match', 'fixes', 'practice', 'prep', 'about']

function MatchTab({ job }: { job: MyJobDetail }) {
  const resumes = useMyResumes()
  const add = useAddResume()
  const check = useCheckMatch(job.id)
  const match = job.match_detail
  const list = resumes.data ?? []
  const fallback = match?.resume_id ?? list.find((r) => r.is_default)?.id ?? list[0]?.id ?? ''
  const [picked, setPicked] = useState<string | null>(null)
  const [other, setOther] = useState(false)
  const chosen = picked ?? fallback
  const busy = Boolean(match && isChecking(match))
  const failed = match?.status === 'failed'
  // Check again only with another resume, or after a failed check.
  const canCheck =
    !job.closed && Boolean(chosen) && !busy && (!match || failed || chosen !== match.resume_id)
  // The picker: straight away for the first check with several resumes, else on request.
  const picker = !job.closed && list.length > 0 && (match ? other : list.length > 1)

  return (
    <div className="space-y-6">
      {!resumes.isPending && list.length === 0 && <ResumesCard />}
      <Card>
        <CardContent className="space-y-5 pt-4 sm:pt-6">
          {match ? (
            <MatchResult match={match} />
          ) : job.closed ? (
            <p className="text-sm text-muted-foreground">This job is closed.</p>
          ) : null}
          {picker && (
            <div className="space-y-3">
              <Field id="match-resume" label="Resume">
                <Select
                  id="match-resume"
                  value={chosen}
                  onChange={(e) => setPicked(e.target.value)}
                >
                  {list.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.filename}
                      {r.is_default ? ' (default)' : ''}
                    </option>
                  ))}
                </Select>
              </Field>
              {add.isPending ? (
                <WorkInProgress title="Reading your resume…" />
              ) : (
                <FilesDropzone
                  compact
                  label="Upload one for this job"
                  hint="PDF"
                  accept="application/pdf,.pdf"
                  onFiles={(files) =>
                    files[0] &&
                    add.mutate(
                      { file: files[0], makeDefault: false },
                      { onSuccess: (r) => setPicked(r.id) },
                    )
                  }
                />
              )}
            </div>
          )}
          {!job.closed && list.length > 0 && (
            <div className="flex flex-wrap items-center gap-3">
              {(!match || failed || other) && (
                <Button
                  onClick={() => check.mutate(chosen)}
                  disabled={!canCheck}
                  pending={check.isPending}
                  pendingText="Sending…"
                >
                  <Search aria-hidden />
                  {!match ? 'Check my match' : failed ? 'Try again' : 'Check again'}
                </Button>
              )}
              {match && !busy && !failed && (
                <Button variant="ghost" size="sm" onClick={() => setOther(!other)}>
                  {other ? 'Cancel' : 'Use another resume'}
                </Button>
              )}
              {!match && (
                <span className="text-xs text-muted-foreground">
                  The hiring team sees your result.
                </span>
              )}
            </div>
          )}
          {(check.error ?? add.error) && (
            <p role="alert" className="text-sm text-destructive">
              {(check.error ?? add.error)?.message}
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

function PracticeTab({ job }: { job: MyJobDetail }) {
  const scored = job.match?.status === 'scored'
  const practice = usePractice(publishedBase(job.id), scored)
  if (!job.match)
    return (
      <EmptyState
        title="Check your match first"
        description="Practice opens after you check your match."
      />
    )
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
        <PracticeList view={view} base={publishedBase(job.id)} />
      </CardContent>
    </Card>
  )
}

function PrepTab({ job }: { job: MyJobDetail }) {
  const base = accountPortal(job.id)
  const portal = usePortal(base, Boolean(job.match) && job.prep_available)
  if (!job.match)
    return (
      <EmptyState
        title="Check your match first"
        description="Prep opens after you check your match."
      />
    )
  if (!job.prep_available) return <EmptyState title="No prep for this job yet" />
  if (portal.isPending) return <Skeleton className="h-64" />
  if (portal.isError)
    return (
      <EmptyState
        title={isNotFound(portal.error) ? 'No prep material for this job' : 'Couldn’t load'}
        description={portal.error.message}
      />
    )
  return (
    <div className="space-y-6">
      <PortalContent base={base} view={portal.data} greeting={false} />
    </div>
  )
}

/** One published job for a candidate: their match, the job's prep, the description. */
export function MyJobPage() {
  const { openingId = '' } = useParams()
  const job = useMyJob(openingId)
  // The tab lives in the URL (replace, not push), like the team's job page: a refresh or a
  // shared link opens the same tab.
  const [params, setParams] = useSearchParams()
  const requested = params.get('tab') as Tab | null
  const tab: Tab = requested && TABS.includes(requested) ? requested : 'match'

  function setTab(next: Tab) {
    const out = new URLSearchParams(params)
    if (next === 'match') out.delete('tab')
    else out.set('tab', next)
    setParams(out, { replace: true })
  }

  if (job.isPending) return <Skeleton className="h-64" />
  if (job.isError)
    return (
      <div className="space-y-4">
        <BackLink fallback={{ to: '/my/jobs', label: 'Jobs' }} />
        <EmptyState
          title={isNotFound(job.error) ? 'This job isn’t shared any more' : 'Couldn’t load'}
          description={isNotFound(job.error) ? 'It may have been filled.' : job.error.message}
        />
      </div>
    )
  const j = job.data
  return (
    <div className="space-y-6">
      <BackLink fallback={{ to: '/my/jobs', label: 'Jobs' }} />
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 space-y-1.5">
          <h1 className="text-2xl font-semibold sm:text-3xl">{j.title}</h1>
          <p className="text-muted-foreground">
            <span className="font-medium text-foreground">{j.company}</span>
            {j.location && ` · ${j.location}`}
          </p>
          <OpeningDates postedAt={j.posted_at} closesAt={j.closed ? null : j.closes_at} />
        </div>
        {j.closed ? (
          <span className="text-sm text-muted-foreground">
            {closedText(j.closed_reason, 'candidate')}
          </span>
        ) : (
          <a href={j.url} {...OUTSIDE} className={buttonVariants({ className: 'shrink-0' })}>
            Apply
            <ExternalLink aria-hidden />
          </a>
        )}
      </div>
      <Tabs<Tab>
        label="About this job"
        value={tab}
        onChange={setTab}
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
          <FixesPanel base={publishedBase(j.id)} scored={j.match?.status === 'scored'} />
        )}
        {tab === 'practice' && <PracticeTab job={j} />}
        {tab === 'prep' && <PrepTab job={j} />}
        {tab === 'about' && (
          <Card>
            <CardContent className="pt-4 sm:pt-6">
              {j.description ? (
                // Text from the company's careers site: plain text only, never HTML.
                <div className="max-w-prose text-sm leading-relaxed whitespace-pre-line">
                  {j.description}
                </div>
              ) : (
                <p className="text-sm text-muted-foreground">See the company’s site.</p>
              )}
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  )
}
