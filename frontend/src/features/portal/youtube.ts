/**
 * YouTube's IFrame Player API, loaded once from youtube.com when a candidate first plays
 * a video. Only the small part we use is typed here (no extra dependency).
 */

export interface YTPlayer {
  getCurrentTime(): number
  destroy(): void
}

interface YTNamespace {
  Player: new (
    el: HTMLElement,
    options: {
      host?: string
      videoId: string
      width?: string
      height?: string
      playerVars?: Record<string, string | number>
      events?: {
        onStateChange?: (event: { data: number }) => void
        onError?: () => void
      }
    },
  ) => YTPlayer
  PlayerState: { ENDED: number; PLAYING: number; PAUSED: number }
}

declare global {
  interface Window {
    YT?: YTNamespace
    onYouTubeIframeAPIReady?: () => void
  }
}

let loading: Promise<YTNamespace> | null = null

export function loadYouTube(): Promise<YTNamespace> {
  if (window.YT?.Player) return Promise.resolve(window.YT)
  loading ??= new Promise<YTNamespace>((resolve, reject) => {
    const previous = window.onYouTubeIframeAPIReady
    window.onYouTubeIframeAPIReady = () => {
      previous?.()
      if (window.YT) resolve(window.YT)
    }
    const script = document.createElement('script')
    script.src = 'https://www.youtube.com/iframe_api'
    script.async = true
    script.onerror = () => {
      loading = null
      reject(new Error("YouTube couldn't be loaded"))
    }
    document.head.appendChild(script)
  })
  return loading
}

/** The 11-character id of a youtube.com/watch?v= link; null for anything else. */
export function videoId(url: string): string | null {
  try {
    const u = new URL(url)
    if (u.protocol !== 'https:' || !/^(www\.)?youtube\.com$/.test(u.hostname)) return null
    const id = u.searchParams.get('v')
    return id && /^[\w-]{11}$/.test(id) ? id : null
  } catch {
    return null
  }
}
