import { Newspaper, PlayCircle } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/components/ui/button'

import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Stat } from '@/components/ui/stat'
import { formatSeconds } from '@/lib/format'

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

/** Job page, Interview prep tab: how the job's candidates used their prep, in four
 * numbers; where the time went and the top items on request. Per candidate: the
 * Candidates tab ("Prep activity" order) and each candidate's page. */
export function JobEngagementCard({ jobId }: { jobId: string }) {
  const engagement = useJobEngagement(jobId)
  const [details, setDetails] = useState(false)
  const data = engagement.data
  if (engagement.isPending) return <Skeleton className="h-24" />
  if (engagement.isError)
    return (
      <p role="alert" className="text-sm text-destructive">
        Couldn&apos;t load engagement: {engagement.error.message}
      </p>
    )
  if (!data || data.rows.length === 0) return null
  const more =
    data.sections.length > 0 || data.top_videos.length > 0 || data.top_articles.length > 0
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <CardTitle>Engagement</CardTitle>
        {more && (
          <Button
            size="sm"
            variant="ghost"
            aria-expanded={details}
            onClick={() => setDetails(!details)}
          >
            {details ? 'Less' : 'Details'}
          </Button>
        )}
      </CardHeader>
      <CardContent className="space-y-6">
        <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Stat label="Opened" value={`${data.opened} of ${data.invited}`} />
          <Stat label="Watched or read" value={data.engaged} />
          <Stat label="Time" value={formatSeconds(data.active_seconds)} />
          <Stat label="Candidates" value={data.candidates} />
        </dl>
        {details && (
          <>
            {data.sections.length > 0 && (
              <section className="space-y-3">
                <SubHeading>Where the time went</SubHeading>
                <SectionBars sections={data.sections} />
              </section>
            )}
            <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
              <TopItems title="Most watched" items={data.top_videos} icon={PlayCircle} />
              <TopItems title="Most read" items={data.top_articles} icon={Newspaper} />
            </div>
          </>
        )}
      </CardContent>
    </Card>
  )
}
