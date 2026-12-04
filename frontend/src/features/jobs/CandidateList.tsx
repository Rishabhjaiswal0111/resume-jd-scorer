import { ChevronRight, GraduationCap, RotateCcw, Search, X } from 'lucide-react'
import { Link } from 'react-router'

import { ScoreRing } from '@/components/score/score-ring'
import { VerdictBadge } from '@/components/score/verdict-badge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { formatAgo, formatSeconds } from '@/lib/format'
import type { NavState } from '@/lib/navigation'

import { type JobCandidateItem, useRemoveCandidate, useRetryCandidate } from './api'
import { CandidateStatusBadge } from './StatusBadge'

/** The candidate's prep-page activity in a line; nothing until they have a link. */
function PrepLine({ engagement }: { engagement: JobCandidateItem['engagement'] }) {
  if (!engagement || (!engagement.invited && !engagement.visits && !engagement.practised))
    return null
  const e = engagement
  const practice =
    e.practice_total && e.practised ? `Practised ${e.practised} of ${e.practice_total}` : null
  const text = !e.visits
    ? (practice ?? 'Prep not opened')
    : [
        `Prep: ${formatSeconds(e.active_seconds)}`,
        e.videos_watched
          ? `${e.videos_watched} ${e.videos_watched === 1 ? 'video' : 'videos'}`
          : null,
        e.articles_opened
          ? `${e.articles_opened} ${e.articles_opened === 1 ? 'article' : 'articles'}`
          : null,
        practice,
        e.last_active_at ? formatAgo(e.last_active_at) : null,
      ]
        .filter(Boolean)
        .join(' · ')
  return (
    <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
      <GraduationCap className="size-3.5 shrink-0" aria-hidden />
      <span>{text}</span>
    </p>
  )
}

function Row({
  item,
  jobId,
  linkState,
}: {
  item: JobCandidateItem
  jobId: string
  linkState?: NavState
}) {
  const retry = useRetryCandidate(jobId)
  const remove = useRemoveCandidate(jobId)
  const scored = item.status === 'scored'
  return (
    <li className="flex items-center gap-3 p-4 sm:gap-4 sm:px-5">
      {scored ? (
        <ScoreRing score={item.score} verdict={item.verdict} size="sm" />
      ) : (
        <span className="grid size-10 shrink-0 place-items-center rounded-full bg-muted text-sm font-medium text-muted-foreground">
          {item.candidate.name.slice(0, 1).toUpperCase()}
        </span>
      )}
      <Link
        to={`/jobs/${jobId}/candidates/${item.id}`}
        state={linkState}
        className="group min-w-0 flex-1 space-y-1 focus-visible:outline-none"
      >
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="font-medium group-hover:text-primary group-focus-visible:underline">
            {item.candidate.name}
          </span>
          <VerdictBadge verdict={item.verdict} />
          <CandidateStatusBadge status={item.status} />
          {item.source === 'applied' && (
            <Badge tone="accent" title="The candidate checked their match from their own account">
              Applied
            </Badge>
          )}
          {item.source === 'search' && (
            <Badge tone="outline">
              <Search className="size-3" aria-hidden />
              From search
            </Badge>
          )}
        </div>
        {(item.candidate.email || item.candidate.program) && (
          <p className="truncate text-sm text-muted-foreground">
            {[item.candidate.email, item.candidate.program].filter(Boolean).join(' · ')}
          </p>
        )}
        {item.candidate.headline && !(scored && item.summary) && (
          <p className="line-clamp-2 text-sm text-muted-foreground sm:line-clamp-1">
            {item.candidate.headline}
          </p>
        )}
        {scored && item.summary && (
          <p className="line-clamp-2 text-sm text-muted-foreground sm:line-clamp-1">
            {item.summary}
          </p>
        )}
        <PrepLine engagement={item.engagement} />
        {item.status === 'failed' && item.error_message && (
          <p className="text-sm text-destructive">{item.error_message}</p>
        )}
      </Link>
      <div className="flex shrink-0 items-center gap-1">
        {item.status === 'failed' && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => retry.mutate(item.id)}
            pending={retry.isPending}
            pendingText="Retrying…"
          >
            <RotateCcw aria-hidden />
            Retry
          </Button>
        )}
        <Button
          variant="ghost"
          size="icon"
          aria-label={`Remove ${item.candidate.name} from this job`}
          title="Remove from this job"
          disabled={item.status === 'scoring'}
          pending={remove.isPending}
          onClick={() => {
            if (window.confirm(`Remove ${item.candidate.name} from this job?`))
              remove.mutate(item.id)
          }}
        >
          <X aria-hidden />
        </Button>
        <ChevronRight className="hidden size-4 text-muted-foreground sm:block" aria-hidden />
      </div>
    </li>
  )
}

/** The job's candidates, best score first, then those still being scored. */
export function CandidateList(props: {
  items: JobCandidateItem[]
  jobId: string
  /** `useFromHere()` state, so the candidate page's back link returns here. */
  linkState?: NavState
}) {
  return (
    <Card>
      <ul className="divide-y">
        {props.items.map((item) => (
          <Row key={item.id} item={item} jobId={props.jobId} linkState={props.linkState} />
        ))}
      </ul>
    </Card>
  )
}
