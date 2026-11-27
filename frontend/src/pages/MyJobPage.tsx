import { ExternalLink, Search } from 'lucide-react'
import { useState } from 'react'
import { useParams } from 'react-router'

import { BackLink } from '@/components/ui/back-link'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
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
import { MatchResult, ResumesCard } from '@/features/me/parts'
import { closedText } from '@/features/openings/opening-fields'
import { OpeningBadges, OpeningDates, OUTSIDE } from '@/features/openings/parts'
import { accountPortal, usePortal } from '@/features/portal/api'
import { PortalContent } from './PortalContent'
import { isNotFound } from '@/lib/api/client'

type Tab = 'match' | 'prep' | 'about'

function MatchTab({ job }: { job: MyJobDetail }) {
  const resumes = useMyResumes()
  const add = useAddResume()
  const check = useCheckMatch(job.id)
  const match = job.match_detail
  const list = resumes.data ?? []
  const fallback = match?.resume_id ?? list.find((r) => r.is_default)?.id ?? list[0]?.id ?? ''
  const [picked, setPicked] = useState<string | null>(null)
  const chosen = picked ?? fallback
  const busy = Boolean(match && isChecking(match))
  // Check again only with another resume, or after a failed check.
  const canCheck =
    !job.closed &&
    Boolean(chosen) &&
    !busy &&
    (!match || match.status === 'failed' || chosen !== match.resume_id)

  return (
    <div className="space-y-6">
      {!resumes.isPending && list.length === 0 && <ResumesCard />}
      <Card>
        <CardHeader>
          <CardTitle>Your match</CardTitle>
          <CardDescription>
            How your resume matches what this job asks for. The hiring team sees your application
            and this result.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {match ? (
            <MatchResult match={match} />
          ) : job.closed ? (
            <p className="text-sm text-muted-foreground">This job is no longer open.</p>
          ) : (
            <p className="text-sm text-muted-foreground">
              {list.length
                ? 'Not checked yet. Checking sends the resume you pick to the hiring team for this job.'
                : 'Add your resume first.'}
            </p>
          )}
          {!job.closed && list.length > 0 && (
            <div className="space-y-3 rounded-lg border p-3">
              <Field
                id="match-resume"
                label={match ? 'Check again with' : 'Resume for this job'}
                hint="Each job can use a different resume; your default is picked unless you change it."
              >
                <Select
                  id="match-resume"
                  value={chosen}
                  onChange={(e) => setPicked(e.target.value)}
                >
                  {list.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.filename}
                      {r.is_default ? ' (default)' : ''}
                      {r.id === match?.resume_id ? ' (used for this result)' : ''}
                    </option>
                  ))}
                </Select>
              </Field>
              {add.isPending ? (
                <WorkInProgress title="Reading your resume…" />
              ) : (
                <FilesDropzone
                  compact
                  label="Or upload a resume just for this job"
                  hint="PDF. Added to your resumes; your default stays the same."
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
              <Button
                onClick={() => check.mutate(chosen)}
                disabled={!canCheck}
                pending={check.isPending}
                pendingText="Sending…"
              >
                <Search aria-hidden />
                {!match
                  ? 'Check my match'
                  : match.status === 'failed'
                    ? 'Try again'
                    : 'Check with this resume'}
              </Button>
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

function PrepTab({ job }: { job: MyJobDetail }) {
  const base = accountPortal(job.id)
  const portal = usePortal(base, Boolean(job.match) && job.prep_available)
  if (!job.match)
    return (
      <EmptyState
        title="Check your match first"
        description="Interview prep for this job opens once you’ve checked your match."
      />
    )
  if (!job.prep_available)
    return (
      <EmptyState
        title="No prep material for this job"
        description="The hiring team hasn’t shared interview prep for you on this job."
      />
    )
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
  const [tab, setTab] = useState<Tab>('match')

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
          <OpeningBadges
            family={j.role_family_label}
            seniority={j.seniority_label}
            mentionsMba={j.mentions_mba}
            closed={j.closed}
          />
        </div>
        {j.closed ? (
          <span className="text-sm text-muted-foreground">
            {closedText(j.closed_reason, 'candidate')}
          </span>
        ) : (
          <a href={j.url} {...OUTSIDE} className={buttonVariants({ className: 'shrink-0' })}>
            Apply on their site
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
          { value: 'prep', label: 'Interview prep', shortLabel: 'Prep' },
          { value: 'about', label: 'Description' },
        ]}
      />
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === 'match' && <MatchTab job={j} />}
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
                <p className="text-sm text-muted-foreground">
                  Read the full description on the company’s careers page.
                </p>
              )}
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  )
}
