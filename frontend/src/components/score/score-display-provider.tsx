import { useCallback, useMemo, useState, type ReactNode } from 'react'

import {
  readStoredScoreDisplay,
  ScoreDisplayContext,
  storeScoreDisplay,
  type ScoreDisplay,
} from './score-display'

/** Holds the score display mode for the whole app; remembered per browser. */
export function ScoreDisplayProvider({ children }: { children: ReactNode }) {
  const [mode, setModeState] = useState<ScoreDisplay>(readStoredScoreDisplay)
  const setMode = useCallback((next: ScoreDisplay) => {
    setModeState(next)
    storeScoreDisplay(next)
  }, [])
  const value = useMemo(() => ({ mode, setMode }), [mode, setMode])
  return <ScoreDisplayContext value={value}>{children}</ScoreDisplayContext>
}
