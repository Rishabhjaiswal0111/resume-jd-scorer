import { ArrowRight, FileText } from 'lucide-react'
import { Link, useParams } from 'react-router'

import { ScoreRing } from '@/components/score/score-ring'
import { VerdictBadge } from '@/components/score/verdict-badge'
import { BackLink } from '@/components/ui/back-link'
import { Badge } from '@/components/ui/badge'
import { buttonVariants } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Skeleton } from '@/components/ui/skeleton'
import { Stat } from '@/components/ui/stat'
import { useCandidateProfile } from '@/features/analytics/api'
import { PrepStateBadge } from '@/features/analytics/parts'
import { isNotFound } from '@/lib/api/client'
import { formatAgo, formatDateTime, formatSeconds } from '@/lib/format'
import { useFromHere } from '@/lib/navigation'

/** One candidate account across every job they checked: matches and prep activity. */
export function AnalyticsCandidatePage() {
  const { userId = '' } = useParams()
  const profile = useCandidateProfile(userId)
  const linkState = useFromHere('Candidate')
  const back = <BackLink fallback={{ to: '/analytics', label: 'Analytics' }} />

  if (profile.isPending) return <Skeleton className="h-64" />
  if (profile.isError)
    return (
      <div className="space-y-4">
        {back}
        <EmptyState
          title={isNotFound(profile.error) ? 'Candidate not found' : 'Couldn’t load'}
          description={profile.error.message}
        />
      </div>
    )
  const p = profile.data
  const best = p.applications
    .filter((a) => a.score)
    .sort((a, b) => Number(b.score) - Number(a.score))[0]
  return (
    <div className="space-y-6">
      {back}
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold sm:text-3xl">{p.name}</h1>
        <p className="text-muted-foreground">
          {p.email}
          {p.program ? ` · ${p.program}` : ''} · joined {formatAgo(p.signed_up_at)}
        </p>
      </div>
      <Card>
        <CardContent className="pt-4 sm:pt-6">
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
            <Stat label="Jobs checked" value={p.applications.length} />
            <Stat label="Best match" value={best ? `${best.score} · ${best.job_title}` : '–'} />
            <Stat
              label="Time on prep"
              value={p.active_seconds ? formatSeconds(p.active_seconds) : '–'}
            />
            <Stat label="Videos watched" value={p.videos} />
            <Stat label="Articles read" value={p.articles} />
            <Stat
              label="Last active"
              value={p.last_active_at ? formatAgo(p.last_active_at) : 'Never'}
            />
          </dl>
        </CardContent>
      </Card>

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Applications</h2>
        {p.applications.length === 0 ? (
          <EmptyState
            title="No match checked yet"
            description={
              p.resumes.length
                ? 'They haven’t checked a job yet.'
                : 'They haven’t added a resume yet.'
            }
          />
        ) : (
          <ul className="space-y-3">
            {p.applications.map((a) => (
              <li key={a.job_candidate_id}>
                <Card>
                  <CardContent className="flex flex-col gap-4 pt-4 sm:pt-6 md:flex-row md:items-start">
                    <ScoreRing score={a.score} verdict={a.verdict} size="sm" />
                    <div className="min-w-0 flex-1 space-y-1.5">
                      <p className="font-medium">{a.job_title}</p>
                      <p className="text-sm text-muted-foreground">
                        {a.company ? `${a.company} · ` : ''}
                        {a.mine ? 'Your job' : `${a.owner}'s job`} · checked{' '}
                        {formatDateTime(a.checked_at)} with {a.resume_filename}
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        <VerdictBadge verdict={a.verdict} />
                        {a.status !== 'scored' && (
                          <Badge tone={a.status === 'failed' ? 'danger' : 'accent'}>
                            {a.status === 'failed' ? 'Couldn’t check' : 'Checking…'}
                          </Badge>
                        )}
                        <PrepStateBadge state={a.prep_state} />
                      </div>
                      {a.summary && <p className="text-sm">{a.summary}</p>}
                      <p className="text-sm text-muted-foreground">
                        {a.engagement.visits
                          ? `Prep: ${a.engagement.visits} visit${a.engagement.visits === 1 ? '' : 's'}, ${formatSeconds(a.engagement.active_seconds)}, ${a.engagement.videos_watched} video${a.engagement.videos_watched === 1 ? '' : 's'}, ${a.engagement.articles_opened} article${a.engagement.articles_opened === 1 ? '' : 's'}`
                          : 'Prep not opened yet'}
                        {a.engagement.last_active_at
                          ? ` · last ${formatAgo(a.engagement.last_active_at)}`
                          : ''}
                      </p>
                    </div>
                    {a.mine && (
                      <Link
                        to={`/jobs/${a.job_id}/candidates/${a.job_candidate_id}`}
                        state={linkState}
                        className={buttonVariants({
                          size: 'sm',
                          variant: 'outline',
                          className: 'shrink-0',
                        })}
                      >
                        Scorecard & activity
                        <ArrowRight aria-hidden />
                      </Link>
                    )}
                  </CardContent>
                </Card>
              </li>
            ))}
          </ul>
        )}
      </section>

      <Card>
        <CardHeader>
          <CardTitle>Resumes</CardTitle>
          <CardDescription>
            What they uploaded; each job can be checked with a different one.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {p.resumes.length === 0 ? (
            <p className="text-sm text-muted-foreground">None yet.</p>
          ) : (
            <ul className="space-y-2">
              {p.resumes.map((r) => (
                <li
                  key={`${r.filename}-${r.uploaded_at}`}
                  className="flex items-center gap-2 text-sm"
                >
                  <FileText className="size-4 text-muted-foreground" aria-hidden />
                  <span className="min-w-0 flex-1 truncate">{r.filename}</span>
                  {r.is_default && <Badge tone="accent">Default</Badge>}
                  <span className="text-xs text-muted-foreground">{formatAgo(r.uploaded_at)}</span>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
