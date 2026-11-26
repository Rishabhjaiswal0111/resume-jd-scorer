import { Ban, Check, Minus, X, type LucideIcon } from 'lucide-react'

import { cn } from '@/lib/utils'

import { BAND_STROKE, BAND_TEXT, fitBand, fitLabel, type ScoreBand } from './score-band'
import { useScoreDisplay } from './score-display'

const SIZES = {
  sm: { box: 40, stroke: 4, text: 'text-xs', icon: 'size-4' },
  lg: { box: 104, stroke: 8, text: 'text-3xl', icon: 'size-8' },
} as const

/** Small rings in "fit" mode: an icon per band (the verdict badge beside it has the words). */
const BAND_ICON: Record<ScoreBand, LucideIcon> = { strong: Check, medium: Minus, weak: X }

/**
 * A score (0-100) as a ring coloured by band. With numbers hidden (score display "label")
 * the ring is drawn full, so its length doesn't hint at the number, and shows the fit
 * instead: the words on a large ring, an icon on a small one.
 */
export function ScoreRing({
  score,
  verdict,
  size = 'lg',
  className,
}: {
  score: string | null
  /** The backend's verdict; preferred over the score's band for the fit label. */
  verdict?: string | null
  size?: keyof typeof SIZES
  className?: string
}) {
  const { showNumbers } = useScoreDisplay()
  const value = Number(score ?? 0)
  const { box, stroke, text, icon } = SIZES[size]
  const radius = (box - stroke) / 2
  const circumference = 2 * Math.PI * radius
  const band = fitBand(score, verdict)
  const label = fitLabel(score, verdict) ?? 'Not scored'
  const fill = showNumbers ? Math.min(100, Math.max(0, value)) / 100 : 1
  const Icon = verdict === 'Not eligible' ? Ban : BAND_ICON[band]
  return (
    <div
      className={cn('relative inline-grid shrink-0 place-items-center', className)}
      style={{ width: box, height: box }}
      role="img"
      aria-label={showNumbers ? `Score ${score ?? 'unknown'} out of 100` : label}
      title={showNumbers ? undefined : label}
    >
      <svg width={box} height={box} className="-rotate-90" aria-hidden>
        <circle
          cx={box / 2}
          cy={box / 2}
          r={radius}
          fill="none"
          strokeWidth={stroke}
          className="stroke-muted"
        />
        <circle
          cx={box / 2}
          cy={box / 2}
          r={radius}
          fill="none"
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={circumference * (1 - fill)}
          className={BAND_STROKE[band]}
        />
      </svg>
      {showNumbers ? (
        <span className={cn('absolute font-semibold tabular-nums', text, BAND_TEXT[band])}>
          {score ?? '–'}
        </span>
      ) : size === 'lg' ? (
        <span
          className={cn(
            'absolute max-w-18 text-center text-base leading-tight font-semibold text-balance',
            BAND_TEXT[band],
          )}
          aria-hidden
        >
          {label}
        </span>
      ) : (
        <Icon className={cn('absolute', icon, BAND_TEXT[band])} strokeWidth={3} aria-hidden />
      )}
    </div>
  )
}
