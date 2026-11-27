import { Info } from 'lucide-react'
import { useCallback, useMemo, useState } from 'react'

import { EmptyState } from '@/components/ui/empty-state'
import { hasContent } from '@/features/prep/api'
import { PrepPackView } from '@/features/prep/PrepPackView'
import { ItemActionsContext, VideoPlayerContext } from '@/features/prep/video-player'

import { useTracker, type PortalView } from '@/features/portal/api'
import { ReportItem } from '@/features/portal/ReportItem'
import { YouTubePlayer } from '@/features/portal/YouTubePlayer'

type Pack = PortalView['pack']

function withoutItems(pack: Pack, ids: Set<string>): Pack {
  if (!ids.size) return pack
  const keep = <T extends { id: string }>(items: T[]) => items.filter((i) => !ids.has(i.id))
  const topics = (list: Pack['topics']) =>
    list.map((t) => ({ ...t, videos: keep(t.videos), news: keep(t.news) }))
  return {
    ...pack,
    role_videos: keep(pack.role_videos),
    topics: topics(pack.topics),
    company_updates: topics(pack.company_updates),
  }
}

/**
 * A candidate's interview prep for one job (no scores or recruiter details), with the
 * activity tracker the hiring team's analytics read. Used by the link page and by the
 * candidate's own account; `base` is where its API lives (linkPortal / accountPortal).
 */
export function PortalContent({
  base,
  view,
  greeting = true,
}: {
  base: string
  view: PortalView
  /** "Hi Asha," and the page heading: off when the page has its own heading. */
  greeting?: boolean
}) {
  const tracker = useTracker(base, !view.off)
  const [active, setActive] = useState<string | null>(null)
  // Items this candidate reported: gone from their page at once.
  const [reported, setReported] = useState<Set<string>>(() => new Set())
  const report = useCallback(
    (item: { id: string; title: string }) => (
      <ReportItem
        base={base}
        item={item}
        onReported={(id) => setReported((prev) => new Set(prev).add(id))}
      />
    ),
    [base],
  )
  const pack = useMemo(() => withoutItems(view.pack, reported), [view.pack, reported])
  const player = useMemo(
    () => ({
      active,
      play: (video: { id: string }) => setActive(video.id),
      player: (video: { id: string; url: string; title: string }) => (
        <YouTubePlayer video={video} tracker={tracker} />
      ),
    }),
    [active, tracker],
  )

  if (view.off)
    return (
      <EmptyState
        title="No prep material for this job"
        description="The hiring team hasn’t shared interview prep for this role."
      />
    )

  return (
    <>
      <section data-track-section="intro" className="space-y-3">
        {greeting && (
          <div className="space-y-1">
            {view.first_name && <p className="text-muted-foreground">Hi {view.first_name},</p>}
            <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
              Prepare for your {view.job_title} interview
            </h1>
            <p className="text-muted-foreground">
              {view.company
                ? `Recent news about ${view.company}, and videos on the questions this role often gets.`
                : 'Recent news and videos on the questions this role often gets.'}
            </p>
          </div>
        )}
        <p className="flex items-start gap-2 rounded-lg bg-muted px-3 py-2 text-sm text-muted-foreground">
          <Info className="mt-0.5 size-4 shrink-0" aria-hidden />
          <span>
            Your activity on this page (what you open, click and watch, and for how long) is shared
            with the hiring team.
          </span>
        </p>
      </section>
      {reported.size > 0 && (
        <p role="status" className="text-sm text-muted-foreground">
          Thanks for reporting. It&apos;s hidden for you, and the hiring team will review it.
        </p>
      )}
      {!pack.fetched_at && !hasContent(pack) ? (
        <EmptyState
          title="Your material is being put together"
          description="The hiring team is preparing it. Check back later."
        />
      ) : (
        <VideoPlayerContext.Provider value={player}>
          <ItemActionsContext.Provider value={report}>
            <PrepPackView pack={pack} roleTitle={view.job_title} />
          </ItemActionsContext.Provider>
        </VideoPlayerContext.Provider>
      )}
    </>
  )
}
