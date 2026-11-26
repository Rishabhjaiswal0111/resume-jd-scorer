import { SegmentedControl } from '@/components/ui/segmented-control'

import { useScoreDisplay, type ScoreDisplay } from './score-display'

const OPTIONS: { value: ScoreDisplay; label: string }[] = [
  { value: 'number', label: 'Score' },
  { value: 'label', label: 'Fit' },
]

/** Header switch: show scores as numbers, or as fit labels only (e.g. for a client). */
export function ScoreDisplayToggle() {
  const { mode, setMode } = useScoreDisplay()
  return (
    <span title="Show scores as numbers, or as fit labels only (Strong / Possible / Weak fit)">
      <SegmentedControl label="Show scores as" value={mode} options={OPTIONS} onChange={setMode} />
    </span>
  )
}
