import { ChevronRight, Newspaper, PlayCircle } from 'lucide-react'
import { Link } from 'react-router'

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Stat } from '@/components/ui/stat'
import { formatDateTime, formatSeconds } from '@/lib/format'
import type { NavState } from '@/lib/navigation'

import { useJobEngagement, type JobEngagement } from './api'
import { SectionBars } from './SectionBars'

const EXTERNAL = { target: '_blank', rel: 'noopener noreferrer nofollow' } as const

function SubHeading({ children }: { children: string }) {
  return (
    <h3 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
      {children}
    </h3>
  )
}

function TopItems({
  title,
  items,
  icon: Icon,
}: {
  title: string
  items: JobEngagement['top_videos']
  icon: typeof PlayCircle
}) {
  if (!items.length) return null
  return (
    <section className="space-y-3">
      <SubHeading>{title}</SubHeading>
      <ul className="space-y-2.5">
        {items.map((item) => (
          <li key={item.url} className="text-sm">
            <a
              href={item.url}
              {...EXTERNAL}
              className="flex items-start gap-2 font-medium hover:underline"
            >
              <Icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
              <span className="min-w-0">{item.title}</span>
            </a>
            <p className="pl-6 text-xs text-muted-foreground">
              {[
                item.topic,
                `${item.candidates} ${item.candidates === 1 ? 'candidate' : 'candidates'}`,
                item.seconds
                  ? item.kind === 'video'
                    ? `${formatSeconds(item.seconds)} watched`
                    : `about ${formatSeconds(item.seconds)} reading`
                  : null,
              ]
                .filter(Boolean)
                .join(' · ')}
            </p>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Job page, Interview prep tab: how the job's candidates used their prep links. */
export function JobEngagementCard({ jobId, linkState }: { jobId: string; linkState?: NavState }) {
  const engagement = useJobEngagement(jobId)
  const data = engagement.data
  return (
    <Card>
      <CardHeader>
        <CardTitle>Candidate engagement</CardTitle>
        <CardDescription>
          Who opened their prep link, how long they spent and what they watched or read. Open a
          candidate for each visit in detail.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        {engagement.isPending && <Skeleton className="h-24" />}
        {engagement.isError && (
          <p role="alert" className="text-sm text-destructive">
            Couldn&apos;t load engagement: {engagement.error.message}
          </p>
        )}
        {data && data.rows.length === 0 && (
          <p className="text-sm text-muted-foreground">
            No prep links yet. Open a candidate and choose &ldquo;Create prep link&rdquo; to send
            them this material.
          </p>
        )}
        {data && data.rows.length > 0 && (
          <>
            <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Stat label="Links sent" value={`${data.invited} of ${data.candidates}`} />
              <Stat label="Opened" value={data.opened} />
              <Stat label="Watched or read" value={data.engaged} />
              <Stat label="Time on the page" value={formatSeconds(data.active_seconds)} />
            </dl>

            <section className="space-y-2">
              <SubHeading>Candidates</SubHeading>
              <ul className="divide-y rounded-lg border">
                {data.rows.map((row) => {
                  const e = row.engagement
                  return (
                    <li key={row.job_candidate_id}>
                      <Link
                        to={`/jobs/${jobId}/candidates/${row.job_candidate_id}`}
                        state={linkState}
                        className="group flex items-center gap-3 px-3 py-2.5 text-sm hover:bg-muted/50"
                      >
                        <span className="min-w-0 flex-1">
                          <span className="block font-medium group-hover:text-primary">
                            {row.name}
                          </span>
                          {(row.email || row.program) && (
                            <span className="block truncate text-xs text-muted-foreground">
                              {[row.email, row.program].filter(Boolean).join(' · ')}
                            </span>
                          )}
                          <span className="block text-xs text-muted-foreground">
                            {e.visits === 0
                              ? e.invited
                                ? 'Not opened yet'
                                : 'Link turned off'
                              : [
                                  `${formatSeconds(e.active_seconds)} on the page`,
                                  `${e.videos_watched} ${e.videos_watched === 1 ? 'video' : 'videos'}`,
                                  `${e.articles_opened} ${e.articles_opened === 1 ? 'article' : 'articles'}`,
                                  e.last_active_at
                                    ? `last active ${formatDateTime(e.last_active_at)}`
                                    : null,
                                ]
                                  .filter(Boolean)
                                  .join(' · ')}
                          </span>
                        </span>
                        <ChevronRight
                          className="size-4 shrink-0 text-muted-foreground"
                          aria-hidden
                        />
                      </Link>
                    </li>
                  )
                })}
              </ul>
            </section>

            {data.sections.length > 0 && (
              <section className="space-y-3">
                <SubHeading>Where the time went</SubHeading>
                <SectionBars sections={data.sections} />
              </section>
            )}
            <div className="grid gap-6 md:grid-cols-2">
              <TopItems title="Most watched" items={data.top_videos} icon={PlayCircle} />
              <TopItems title="Most read" items={data.top_articles} icon={Newspaper} />
            </div>
          </>
        )}
      </CardContent>
    </Card>
  )
}
