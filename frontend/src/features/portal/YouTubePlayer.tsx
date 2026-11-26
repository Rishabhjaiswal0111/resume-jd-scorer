import { ExternalLink } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import type { Tracker } from './tracker'
import { loadYouTube, videoId, type YTPlayer } from './youtube'

type Video = { id: string; url: string; title: string }

/** A video playing in the page (youtube-nocookie.com), reporting play / pause / end and
 *  its position to the tracker. Falls back to a link if YouTube can't load. */
export function YouTubePlayer({ video, tracker }: { video: Video; tracker: Tracker }) {
  const mount = useRef<HTMLDivElement>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const id = videoId(video.url)
    if (!id) {
      setFailed(true)
      return
    }
    let player: YTPlayer | null = null
    let poll: ReturnType<typeof setInterval> | undefined
    let cancelled = false
    const position = () => {
      try {
        return player?.getCurrentTime() ?? 0
      } catch {
        return 0
      }
    }
    loadYouTube()
      .then((YT) => {
        if (cancelled || !mount.current) return
        player = new YT.Player(mount.current, {
          host: 'https://www.youtube-nocookie.com',
          videoId: id,
          width: '100%',
          height: '100%',
          playerVars: { autoplay: 1, rel: 0, playsinline: 1, origin: window.location.origin },
          events: {
            onStateChange: ({ data }) => {
              if (data === YT.PlayerState.PLAYING) tracker.videoState(video.id, 'play', position())
              else if (data === YT.PlayerState.PAUSED)
                tracker.videoState(video.id, 'pause', position())
              else if (data === YT.PlayerState.ENDED)
                tracker.videoState(video.id, 'end', position())
            },
            onError: () => setFailed(true),
          },
        })
        poll = setInterval(() => tracker.videoPosition(video.id, position()), 1000)
      })
      .catch(() => !cancelled && setFailed(true))
    return () => {
      cancelled = true
      clearInterval(poll)
      // Closing the player (another video started) counts as a pause.
      tracker.videoState(video.id, 'pause', position())
      player?.destroy()
    }
  }, [video.id, video.url, tracker])

  if (failed)
    return (
      <div className="grid size-full place-items-center p-4 text-center text-sm">
        <p className="space-y-2">
          <span className="block text-muted-foreground">The video couldn&apos;t play here.</span>
          <a
            href={video.url}
            target="_blank"
            rel="noopener noreferrer nofollow"
            className="inline-flex items-center gap-1 font-medium text-primary"
          >
            Watch on YouTube
            <ExternalLink className="size-3.5" aria-hidden />
          </a>
        </p>
      </div>
    )
  // YouTube replaces the inner div with its iframe; React only owns the outer one.
  return (
    <div className="size-full [&>iframe]:size-full">
      <div ref={mount} />
    </div>
  )
}
