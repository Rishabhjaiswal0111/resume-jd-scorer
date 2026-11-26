import { Check, Copy, ExternalLink, Link2, PlayCircle, Newspaper } from 'lucide-react'
import { useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Stat } from '@/components/ui/stat'
import { formatDate, formatDateTime, formatSeconds } from '@/lib/format'

import {
  portalUrl,
  useCandidateEngagement,
  useCreateInvite,
  useRevokeInvite,
  type CandidateEngagement,
  type TimelineEvent,
  type VisitView,
} from './api'
import { SectionBars } from './SectionBars'

const EXTERNAL = { target: '_blank', rel: 'noopener noreferrer nofollow' } as const

function SubHeading({ children }: { children: string }) {
  return (
    <h3 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
      {children}
    </h3>
  )
}

function CopyLink({ url }: { url: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="space-y-1.5">
      <div className="flex gap-2">
        <Input readOnly value={url} aria-label="Prep link" onFocus={(e) => e.target.select()} />
        <Button
          variant="outline"
          onClick={() =>
            void navigator.clipboard?.writeText(url).then(() => {
              setCopied(true)
              setTimeout(() => setCopied(false), 2000)
            })
          }
        >
          {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
          {copied ? 'Copied' : 'Copy'}
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">
        Copy it now: for privacy the link is shown only once. You can always make a new one.
      </p>
    </div>
  )
}

function Invite({
  data,
  jobId,
  jobCandidateId,
}: {
  data: CandidateEngagement
  jobId: string
  jobCandidateId: string
}) {
  const create = useCreateInvite(jobId, jobCandidateId)
  const revoke = useRevokeInvite(jobId, jobCandidateId)
  const invite = data.invite
  // The token only exists in the response that made it.
  const token = create.data?.token
  const busy = create.isPending || revoke.isPending
  const error = create.error ?? revoke.error

  return (
    <div className="space-y-3">
      {token ? (
        <CopyLink url={portalUrl(token)} />
      ) : invite ? (
        <p className="flex items-start gap-2 text-sm">
          <Link2 className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
          {invite.status === 'active' ? (
            <span>
              Link made {formatDate(invite.created_at)}, works until {formatDate(invite.expires_at)}
            </span>
          ) : (
            <Badge tone="outline">
              {invite.status === 'revoked' ? 'Link turned off' : 'Link expired'}
            </Badge>
          )}
        </p>
      ) : (
        <p className="text-sm text-muted-foreground">
          Send the candidate a private link to this job&apos;s prep material: company news and
          interview videos. What they open and watch shows up here.
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button
          variant={invite ? 'outline' : 'default'}
          size="sm"
          disabled={busy}
          pending={create.isPending}
          pendingText="Making the link…"
          onClick={() => {
            if (
              invite?.status === 'active' &&
              !window.confirm('Make a new link? The one you sent before will stop working.')
            )
              return
            create.mutate()
          }}
        >
          <Link2 aria-hidden />
          {invite ? 'New link' : 'Create prep link'}
        </Button>
        {invite?.status === 'active' && (
          <Button
            variant="ghost"
            size="sm"
            disabled={busy}
            pending={revoke.isPending}
            pendingText="Turning off…"
            onClick={() => {
              if (
                window.confirm(
                  'Turn the link off? The candidate will no longer be able to open it.',
                )
              )
                revoke.mutate(undefined, { onSuccess: () => create.reset() })
            }}
          >
            Turn off
          </Button>
        )}
      </div>
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error.message}
        </p>
      )}
    </div>
  )
}

function eventText(e: TimelineEvent): string {
  const t = e.title ? `“${e.title}”` : ''
  const at = e.percent != null ? ` at ${e.percent}%` : ''
  switch (e.type) {
    case 'open':
      return 'Opened the page'
    case 'click':
      return `Clicked ${t || 'something'}`
    case 'link_open':
      return `Opened the link ${t}`
    case 'news_open':
      return `Opened the article ${t}`
    case 'news_return':
      return `Came back to the page after ${formatSeconds(e.seconds ?? 0)}`
    case 'video_play':
      return `Played ${t}${at}`
    case 'video_pause':
      return `Paused ${t}${at}`
    case 'video_end':
      return `Watched ${t} to the end`
    default:
      return e.type
  }
}

const time = new Intl.DateTimeFormat(undefined, { timeStyle: 'medium' })

function Visit({ visit }: { visit: VisitView }) {
  return (
    <details className="group rounded-lg border px-3 py-2 text-sm">
      <summary className="flex cursor-pointer flex-wrap items-center gap-x-2 gap-y-1 marker:text-muted-foreground">
        <span className="font-medium">{formatDateTime(visit.started_at)}</span>
        <span className="text-muted-foreground">
          · {formatSeconds(visit.active_seconds)} active
          {visit.device ? ` · ${visit.device}` : ''} · {visit.events.length}{' '}
          {visit.events.length === 1 ? 'action' : 'actions'}
        </span>
      </summary>
      <ol className="mt-2 space-y-1.5 border-l pl-3">
        {visit.events.map((e, i) => (
          <li key={i} className="flex gap-3">
            <span className="shrink-0 text-muted-foreground tabular-nums">
              {time.format(new Date(e.at))}
            </span>
            <span className="min-w-0 break-words">{eventText(e)}</span>
          </li>
        ))}
        {visit.events_truncated && (
          <li className="text-muted-foreground">Later actions in this visit are not listed.</li>
        )}
      </ol>
    </details>
  )
}

function Activity({ data }: { data: CandidateEngagement }) {
  const s = data.summary
  if (!s.visits)
    return (
      <p className="text-sm text-muted-foreground">
        {data.invite ? 'Not opened yet.' : 'No activity yet.'}
      </p>
    )
  return (
    <div className="space-y-6">
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="Time on the page" value={formatSeconds(s.active_seconds)} />
        <Stat label="Visits" value={s.visits} />
        <Stat
          label="Videos watched"
          value={`${s.videos_watched}${s.video_seconds ? ` · ${formatSeconds(s.video_seconds)}` : ''}`}
        />
        <Stat label="Articles opened" value={s.articles_opened} />
      </dl>
      <p className="text-xs text-muted-foreground">
        First opened {s.opened_at ? formatDateTime(s.opened_at) : '–'} · last active{' '}
        {s.last_active_at ? formatDateTime(s.last_active_at) : '–'}
      </p>

      {data.sections.length > 0 && (
        <section className="space-y-3">
          <SubHeading>Where the time went</SubHeading>
          <SectionBars sections={data.sections} />
        </section>
      )}

      {data.videos.length > 0 && (
        <section className="space-y-3">
          <SubHeading>Videos</SubHeading>
          <ul className="space-y-3">
            {data.videos.map((v) => (
              <li key={v.url} className="space-y-1.5 text-sm">
                <a
                  href={v.url}
                  {...EXTERNAL}
                  className="flex items-start gap-2 font-medium hover:underline"
                >
                  <PlayCircle
                    className="mt-0.5 size-4 shrink-0 text-muted-foreground"
                    aria-hidden
                  />
                  <span className="min-w-0">{v.title}</span>
                </a>
                <div className="flex items-center gap-3 pl-6">
                  <span
                    className="h-1.5 w-24 shrink-0 overflow-hidden rounded-full bg-muted"
                    aria-hidden
                  >
                    <span
                      className="block h-full rounded-full bg-primary/70"
                      style={{ width: `${v.furthest_percent ?? 0}%` }}
                    />
                  </span>
                  <span className="text-xs text-muted-foreground">
                    {[
                      v.topic,
                      `watched ${formatSeconds(v.watched_seconds)}`,
                      v.finished
                        ? 'to the end'
                        : v.furthest_percent != null
                          ? `reached ${v.furthest_percent}%`
                          : null,
                      v.plays > 1 ? `played ${v.plays} times` : null,
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {data.articles.length > 0 && (
        <section className="space-y-3">
          <SubHeading>Articles</SubHeading>
          <ul className="space-y-3">
            {data.articles.map((a) => (
              <li key={a.url} className="space-y-0.5 text-sm">
                <a
                  href={a.url}
                  {...EXTERNAL}
                  className="flex items-start gap-2 font-medium hover:underline"
                >
                  <Newspaper className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                  <span className="min-w-0">{a.title}</span>
                  <ExternalLink
                    className="mt-0.5 size-3.5 shrink-0 text-muted-foreground"
                    aria-hidden
                  />
                </a>
                <p className="pl-6 text-xs text-muted-foreground">
                  {[
                    a.source_name,
                    a.topic,
                    a.opens > 1 ? `opened ${a.opens} times` : 'opened',
                    a.away_seconds ? `about ${formatSeconds(a.away_seconds)} away reading` : null,
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </p>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="space-y-3">
        <SubHeading>Visits</SubHeading>
        <div className="space-y-2">
          {data.visits.map((v) => (
            <Visit key={v.id} visit={v} />
          ))}
        </div>
      </section>
    </div>
  )
}

/** Candidate page: the prep link and everything the candidate did with it. */
export function CandidatePrepActivity({
  jobId,
  jobCandidateId,
}: {
  jobId: string
  jobCandidateId: string
}) {
  const engagement = useCandidateEngagement(jobId, jobCandidateId)
  return (
    <Card>
      <CardHeader>
        <CardTitle>Interview prep</CardTitle>
        <CardDescription>
          The candidate&apos;s private prep page, and what they did on it.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        {engagement.isPending && <Skeleton className="h-24" />}
        {engagement.isError && (
          <p role="alert" className="text-sm text-destructive">
            Couldn&apos;t load prep activity: {engagement.error.message}
          </p>
        )}
        {engagement.data && (
          <>
            <Invite data={engagement.data} jobId={jobId} jobCandidateId={jobCandidateId} />
            <Activity data={engagement.data} />
          </>
        )}
      </CardContent>
    </Card>
  )
}
