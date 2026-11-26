import type { ReactNode } from 'react'

import { cn } from '@/lib/utils'

/**
 * A bar for work that takes a while. With `value` and `max` it fills ("34 of 70"); without
 * them it slides, for work whose end isn't known (reading a page, scoring one resume).
 */
export function ProgressBar(props: {
  value?: number
  max?: number
  /** What is in progress, for screen readers. */
  label: string
  className?: string
}) {
  const known = props.value !== undefined && props.max !== undefined && props.max > 0
  const percent = known
    ? Math.min(100, Math.round(((props.value ?? 0) / (props.max ?? 1)) * 100))
    : 0
  return (
    <div
      role="progressbar"
      aria-label={props.label}
      aria-valuemin={known ? 0 : undefined}
      aria-valuemax={known ? props.max : undefined}
      aria-valuenow={known ? props.value : undefined}
      className={cn('h-1.5 w-full overflow-hidden rounded-full bg-primary/15', props.className)}
    >
      {known ? (
        <div
          className="h-full rounded-full bg-primary transition-[width] duration-500"
          style={{ width: `${percent}%` }}
        />
      ) : (
        <div className="h-full w-2/5 animate-progress rounded-full bg-primary motion-reduce:w-full motion-reduce:animate-none motion-reduce:opacity-60" />
      )}
    </div>
  )
}

/**
 * Something running in the background, in one look everywhere: what is happening, how
 * far along when known, and what the person can do meanwhile.
 */
export function WorkInProgress(props: {
  title: ReactNode
  detail?: ReactNode
  value?: number
  max?: number
  /** "34 of 70 companies": shown beside the title when value and max are known. */
  count?: ReactNode
  className?: string
}) {
  return (
    <div
      className={cn('space-y-2 rounded-lg bg-accent/50 px-4 py-3 text-sm', props.className)}
      aria-live="polite"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <p className="font-medium text-accent-foreground">{props.title}</p>
        {props.count && <p className="text-muted-foreground tabular-nums">{props.count}</p>}
      </div>
      <ProgressBar
        value={props.value}
        max={props.max}
        label={typeof props.title === 'string' ? props.title : 'In progress'}
      />
      {props.detail && <p className="text-muted-foreground">{props.detail}</p>}
    </div>
  )
}
