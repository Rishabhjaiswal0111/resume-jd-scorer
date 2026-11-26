import { createContext, type ReactNode } from 'react'

import type { PrepItem } from './api'

/**
 * The candidate portal plays videos in the page (so watch time can be measured) instead of
 * linking out. It provides this; without it (the recruiter's page) a video is a link.
 */
export const VideoPlayerContext = createContext<{
  active: string | null
  play: (video: PrepItem) => void
  player: (video: PrepItem) => ReactNode
} | null>(null)

/**
 * Buttons shown with each video / article: the recruiter's "Hide", the candidate's
 * "Report". Kept outside the item's link, so a click on them is never a click on the item.
 */
export const ItemActionsContext = createContext<((item: PrepItem) => ReactNode) | null>(null)
