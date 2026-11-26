import { Info } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useParams } from 'react-router'

import { Logo } from '@/components/brand/logo'
import { EmptyState } from '@/components/ui/empty-state'
import { Skeleton } from '@/components/ui/skeleton'
import { usePortal, useTracker, type PortalView } from '@/features/portal/api'
import { ReportItem } from '@/features/portal/ReportItem'
import { YouTubePlayer } from '@/features/portal/YouTubePlayer'
import { hasContent } from '@/features/prep/api'
import { ItemActionsContext, VideoPlayerContext } from '@/features/prep/video-player'
import { PrepPackView } from '@/features/prep/PrepPackView'
import { isNotFound } from '@/lib/api/client'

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

/** Keep a private link out of search engines. */
function useNoIndex() {
  useEffect(() => {
    const meta = document.createElement('meta')
    meta.name = 'robots'
    meta.content = 'noindex, nofollow'
    document.head.appendChild(meta)
    return () => meta.remove()
  }, [])
}

/**
 * The candidate's interview-prep page, opened from the link the recruiter sent. Shows the
 * job's material (no scores or recruiter details) and records activity for the recruiter,
 * which the page says plainly.
 */
export function PortalPage() {
  const { token = '' } = useParams()
  const portal = usePortal(token)
  const tracker = useTracker(token, portal.isSuccess)
  const [active, setActive] = useState<string | null>(null)
  // Items this candidate reported: gone from their page at once.
  const [reported, setReported] = useState<Set<string>>(() => new Set())
  const report = useCallback(
    (item: { id: string; title: string }) => (
      <ReportItem
        token={token}
        item={item}
        onReported={(id) => setReported((prev) => new Set(prev).add(id))}
      />
    ),
    [token],
  )
  const pack = useMemo(
    () => (portal.data ? withoutItems(portal.data.pack, reported) : undefined),
    [portal.data, reported],
  )
  useNoIndex()

  const title = portal.data?.job_title
  useEffect(() => {
    if (title) document.title = `Interview prep · ${title}`
  }, [title])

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

  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b bg-background">
        <div className="mx-auto flex h-14 max-w-5xl items-center px-4">
          <Logo />
        </div>
      </header>
      <main className="mx-auto w-full max-w-5xl flex-1 space-y-6 px-4 py-6 sm:py-8">
        {portal.isPending && (
          <div className="space-y-4">
            <Skeleton className="h-10 w-2/3" />
            <Skeleton className="h-64" />
          </div>
        )}
        {portal.isError && (
          <EmptyState
            title={isNotFound(portal.error) ? 'This link isn’t valid any more' : 'Couldn’t load'}
            description={
              isNotFound(portal.error)
                ? 'Ask the recruiter who sent it for a new link.'
                : portal.error.message
            }
          />
        )}
        {portal.data && (
          <>
            <section data-track-section="intro" className="space-y-3">
              <div className="space-y-1">
                {portal.data.first_name && (
                  <p className="text-muted-foreground">Hi {portal.data.first_name},</p>
                )}
                <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
                  Prepare for your {portal.data.job_title} interview
                </h1>
                <p className="text-muted-foreground">
                  {portal.data.company
                    ? `Recent news about ${portal.data.company}, and videos on the questions this role often gets.`
                    : 'Recent news and videos on the questions this role often gets.'}
                </p>
              </div>
              <p className="flex items-start gap-2 rounded-lg bg-muted px-3 py-2 text-sm text-muted-foreground">
                <Info className="mt-0.5 size-4 shrink-0" aria-hidden />
                <span>
                  Your activity on this page (what you open, click and watch, and for how long) is
                  shared with the hiring team.
                </span>
              </p>
            </section>
            {reported.size > 0 && (
              <p role="status" className="text-sm text-muted-foreground">
                Thanks for reporting. It&apos;s hidden for you, and the hiring team will review it.
              </p>
            )}
            {!pack || (!pack.fetched_at && !hasContent(pack)) ? (
              <EmptyState
                title="Your material is being put together"
                description="Check back in a few minutes."
              />
            ) : (
              <VideoPlayerContext.Provider value={player}>
                <ItemActionsContext.Provider value={report}>
                  <PrepPackView pack={pack} roleTitle={portal.data.job_title} />
                </ItemActionsContext.Provider>
              </VideoPlayerContext.Provider>
            )}
          </>
        )}
      </main>
    </div>
  )
}
