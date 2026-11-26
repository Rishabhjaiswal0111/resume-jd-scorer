import { createContext, useContext } from 'react'

/**
 * How scores are shown everywhere: as numbers ("77") or as fit labels only ("Strong fit"),
 * e.g. when the screen is shared with a client. Every score display reads this; never print
 * a raw score without checking it.
 */
export type ScoreDisplay = 'number' | 'label'

export const SCORE_DISPLAY_KEY = 'jd-scorer:score-display'

export function readStoredScoreDisplay(): ScoreDisplay {
  try {
    return localStorage.getItem(SCORE_DISPLAY_KEY) === 'label' ? 'label' : 'number'
  } catch {
    return 'number' // storage blocked (private window): fall back to the default
  }
}

export function storeScoreDisplay(mode: ScoreDisplay) {
  try {
    localStorage.setItem(SCORE_DISPLAY_KEY, mode)
  } catch {
    // Not saved; the choice still applies until the page reloads.
  }
}

export const ScoreDisplayContext = createContext<{
  mode: ScoreDisplay
  setMode: (mode: ScoreDisplay) => void
}>({ mode: 'number', setMode: () => {} })

/** `showNumbers` is false when scores must appear as fit labels only. */
export function useScoreDisplay() {
  const ctx = useContext(ScoreDisplayContext)
  return { ...ctx, showNumbers: ctx.mode === 'number' }
}
