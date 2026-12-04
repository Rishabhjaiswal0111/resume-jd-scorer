import { ExternalLink, PlayCircle } from 'lucide-react'
import { useContext } from 'react'

import { formatDate } from '@/lib/format'

import type { PrepItem } from './api'
import { formatDuration, formatViews } from './format'
import { ItemActionsContext, VideoPlayerContext } from './video-player'

// Titles, channels and links come from the internet: rendered as text only, links open in
// a new tab without a referrer or window.opener.
export const EXTERNAL = { target: '_blank', rel: 'noopener noreferrer nofollow' } as const

function Meta({ parts }: { parts: (string | null | undefined)[] }) {
  const shown = parts.filter(Boolean)
  return shown.length ? <p className="text-xs text-muted-foreground">{shown.join(' · ')}</p> : null
}

function Thumbnail({ video, hover }: { video: PrepItem; hover?: boolean }) {
  return (
    <div className="relative aspect-video overflow-hidden rounded-lg bg-muted">
      {video.thumbnail_url ? (
        <img
          src={video.thumbnail_url}
          alt=""
          loading="lazy"
          referrerPolicy="no-referrer"
          className={
            hover
              ? 'size-full object-cover transition-opacity group-hover:opacity-90'
              : 'size-full object-cover'
          }
        />
      ) : (
        <PlayCircle className="absolute inset-0 m-auto size-8 text-muted-foreground" aria-hidden />
      )}
      {video.duration_seconds != null && (
        <span className="absolute right-1.5 bottom-1.5 rounded bg-foreground/80 px-1.5 py-0.5 text-xs font-medium text-background tabular-nums">
          {formatDuration(video.duration_seconds)}
        </span>
      )}
    </div>
  )
}

function VideoText({ video }: { video: PrepItem }) {
  return (
    <div className="space-y-0.5">
      <p className="line-clamp-2 text-sm font-medium group-hover:underline">{video.title}</p>
      <Meta
        parts={[video.source_name, video.view_count != null ? formatViews(video.view_count) : null]}
      />
    </div>
  )
}

function VideoBody({ video }: { video: PrepItem }) {
  const inPage = useContext(VideoPlayerContext)
  const track = { 'data-item-id': video.id, 'data-item-kind': 'video' }
  if (inPage) {
    if (inPage.active === video.id)
      return (
        <div className="flex flex-col gap-2" {...track}>
          <div className="aspect-video overflow-hidden rounded-lg bg-muted">
            {inPage.player(video)}
          </div>
          <VideoText video={video} />
        </div>
      )
    return (
      <button
        type="button"
        onClick={() => inPage.play(video)}
        aria-label={`Play: ${video.title}`}
        data-track-label={`Play: ${video.title}`}
        {...track}
        className="group flex w-full flex-col gap-2 rounded-lg text-left focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      >
        <Thumbnail video={video} hover />
        <VideoText video={video} />
      </button>
    )
  }
  return (
    <a
      href={video.url}
      {...EXTERNAL}
      {...track}
      className="group flex flex-col gap-2 rounded-lg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
    >
      <Thumbnail video={video} hover />
      <VideoText video={video} />
    </a>
  )
}

export function VideoCard({ video }: { video: PrepItem }) {
  const actions = useContext(ItemActionsContext)
  if (!actions) return <VideoBody video={video} />
  return (
    <div className="flex flex-col gap-1">
      <VideoBody video={video} />
      <div className="flex justify-end">{actions(video)}</div>
    </div>
  )
}

export function VideoGrid({ videos }: { videos: PrepItem[] }) {
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {videos.map((v) => (
        <VideoCard key={v.url} video={v} />
      ))}
    </div>
  )
}

export function NewsList({ items }: { items: PrepItem[] }) {
  const actions = useContext(ItemActionsContext)
  return (
    <ul className="divide-y">
      {items.map((n) => (
        // Phones: actions go under the headline (as on video cards) so it keeps the width.
        <li
          key={n.url}
          className="flex flex-col gap-1 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-start sm:gap-2"
        >
          <a
            href={n.url}
            {...EXTERNAL}
            data-item-id={n.id}
            data-item-kind="news"
            className="group flex min-w-0 flex-1 items-start gap-2 rounded-md focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            <span className="min-w-0 flex-1 space-y-0.5">
              <span className="block text-sm font-medium group-hover:underline">{n.title}</span>
              <Meta parts={[n.source_name, n.published_at ? formatDate(n.published_at) : null]} />
            </span>
            <ExternalLink className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" aria-hidden />
          </a>
          {actions && <div className="flex justify-end">{actions(n)}</div>}
        </li>
      ))}
    </ul>
  )
}
