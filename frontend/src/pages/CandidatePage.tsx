import { ChevronLeft, ChevronRight, RotateCcw } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router'

import { BackLink } from '@/components/ui/back-link'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { DocumentPreview } from '@/components/ui/document-preview'
import { EmptyState } from '@/components/ui/empty-state'
import { WorkInProgress } from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'
import {
  resumeUrl,
  useJobCandidate,
  useJobCandidates,
  usePrefetchJobCandidate,
  useRetryCandidate,
} from '@/features/jobs/api'
import { CandidatePrepActivity } from '@/features/engagement/CandidatePrepActivity'
import { RunResult } from '@/features/scoring/RunResult'
import { isNotFound } from '@/lib/api/client'
import { readFrom, useFromHere } from '@/lib/navigation'
import { cn } from '@/lib/utils'

const isEditable = (el: EventTarget | null) =>
  el instanceof HTMLElement &&
  (el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName))

/**
 * "‹ 2 of 7 ›": step through the job's candidates (best score first, as on the job page)
 * without going back to the list. Replaces the history entry, so Back still returns to
 * wherever the first candidate was opened from. ← / → keys do the same.
 */
function CandidatePager({ jobId, jobCandidateId }: { jobId: string; jobCandidateId: string }) {
  const list = useJobCandidates(jobId)
  const location = useLocation()
  const navigate = useNavigate()
  const items = list.data ?? []
  const index = items.findIndex((item) => item.id === jobCandidateId)
  const prev = index > 0 ? items[index - 1] : undefined
  const next = index >= 0 && index < items.length - 1 ? items[index + 1] : undefined
  const href = (id: string) => `/jobs/${jobId}/candidates/${id}`
  const prefetch = usePrefetchJobCandidate()
  const prevId = prev?.id
  const nextId = next?.id

  useEffect(() => {
    if (prevId) void prefetch(jobId, prevId)
    if (nextId) void prefetch(jobId, nextId)
    // prefetch is a fresh closure each render; the ids are what matter.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId, prevId, nextId])

  // Read at key-press time (not from this render), so fast repeated presses each move one.
  const live = useRef({ items, state: location.state })
  live.current = { items, state: location.state }
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
      if (isEditable(event.target)) return
      const step = event.key === 'ArrowLeft' ? -1 : event.key === 'ArrowRight' ? 1 : 0
      if (!step) return
      const { items: all, state } = live.current
      const currentId = window.location.pathname.split('/').pop()
      const to = all[all.findIndex((item) => item.id === currentId) + step]
      if (!to || to.id === currentId) return
      event.preventDefault()
      navigate(`/jobs/${jobId}/candidates/${to.id}`, { replace: true, state })
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [jobId, navigate])

  if (index < 0 || items.length < 2) return null
  const step = (to: typeof prev, label: string, Icon: typeof ChevronLeft, keyName: string) =>
    to ? (
      <Link
        to={href(to.id)}
        replace
        state={location.state}
        aria-label={`${label}: ${to.candidate.name}`}
        title={`${label}: ${to.candidate.name} (${keyName})`}
        className={buttonVariants({ variant: 'outline', size: 'icon' })}
      >
        <Icon aria-hidden />
      </Link>
    ) : (
      <Button variant="outline" size="icon" disabled aria-label={label}>
        <Icon aria-hidden />
      </Button>
    )
  return (
    <nav aria-label="Candidates in this job" className="flex shrink-0 items-center gap-2">
      {step(prev, 'Previous candidate', ChevronLeft, '←')}
      <span className="text-sm text-muted-foreground tabular-nums">
        {index + 1} of {items.length}
      </span>
      {step(next, 'Next candidate', ChevronRight, '→')}
    </nav>
  )
}

export function CandidatePage() {
  const { jobId = '', jobCandidateId = '' } = useParams()
  const location = useLocation()
  const detail = useJobCandidate(jobId, jobCandidateId)
  const retry = useRetryCandidate(jobId)
  const fromHere = useFromHere(detail.data?.candidate.name ?? 'Candidate')
  // Opened from somewhere other than its job (e.g. search): also offer the job itself.
  const from = readFrom(location.state)
  const cameFromElsewhere = !!from && from.path.split('?')[0] !== `/jobs/${jobId}`

  if (detail.isPending)
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-1/2" />
        <Skeleton className="h-48" />
      </div>
    )
  if (detail.isError)
    return (
      <EmptyState
        title={isNotFound(detail.error) ? 'Candidate not found' : "Couldn't load candidate"}
        description={isNotFound(detail.error) ? undefined : detail.error.message}
        action={
          <Link to={`/jobs/${jobId}`} className={buttonVariants({ variant: 'outline' })}>
            Back to the job
          </Link>
        }
      />
    )

  const c = detail.data
  return (
    <div
      className={cn('space-y-6 transition-opacity', detail.isPlaceholderData && 'opacity-60')}
      aria-busy={detail.isPlaceholderData}
    >
      <BackLink fallback={{ to: `/jobs/${jobId}`, label: c.job_title }} />
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 space-y-1">
          <h1 className="text-2xl font-semibold sm:text-3xl">{c.candidate.name}</h1>
          {c.candidate.headline && <p className="text-muted-foreground">{c.candidate.headline}</p>}
          {(c.candidate.email || c.candidate.program) && (
            <p className="text-sm text-muted-foreground">
              Applied from their account:{' '}
              {[c.candidate.email, c.candidate.program].filter(Boolean).join(' · ')}
            </p>
          )}
          {cameFromElsewhere && (
            <p className="text-sm text-muted-foreground">
              Scored for{' '}
              <Link to={`/jobs/${jobId}`} state={fromHere} className="font-medium text-primary">
                {c.job_title}
              </Link>
            </p>
          )}
        </div>
        <CandidatePager jobId={jobId} jobCandidateId={jobCandidateId} />
      </div>
      <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <section aria-label="Scorecard" className="min-w-0 space-y-6">
          {c.run && <RunResult run={c.run} />}
          {(c.status === 'queued' || c.status === 'scoring') && (
            <WorkInProgress
              title={c.status === 'queued' ? 'Waiting to be scored…' : 'Scoring this resume…'}
              detail="The scorecard appears here on its own; you can leave this page."
            />
          )}
          {c.status === 'failed' && (
            <Card>
              <CardContent className="flex flex-wrap items-center gap-3 pt-4 text-sm sm:pt-6">
                <p role="alert" className="flex-1 text-destructive">
                  Not scored: {c.error_message}
                </p>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => retry.mutate(c.id)}
                  // While the pager loads the next candidate this is still the previous one.
                  disabled={detail.isPlaceholderData}
                  pending={retry.isPending}
                  pendingText="Retrying…"
                >
                  <RotateCcw aria-hidden />
                  Retry
                </Button>
              </CardContent>
            </Card>
          )}
          <CandidatePrepActivity jobId={jobId} jobCandidateId={jobCandidateId} />
        </section>
        <section aria-label="Resume" className="min-w-0 xl:sticky xl:top-20">
          <Card>
            <CardContent className="space-y-2 pt-4 sm:pt-6">
              <h2 className="text-sm font-medium">Resume · {c.candidate.filename}</h2>
              <DocumentPreview
                title="Resume"
                src={resumeUrl(c.candidate.id)}
                isPdf
                text={c.resume_text}
              />
            </CardContent>
          </Card>
        </section>
      </div>
    </div>
  )
}
