import { Check } from 'lucide-react'
import type { ReactNode } from 'react'

import { cn } from '@/lib/utils'

/**
 * A list row you tick by clicking anywhere on it (not only the small box).
 * `locked` rows can't be ticked and show why instead (e.g. "Already on this job").
 * Links inside still work: clicking a link doesn't toggle the row.
 */
export function CheckRow(props: {
  checked: boolean
  onToggle: () => void
  /** Accessible name for the checkbox, e.g. "Select Asha Rao". */
  label: string
  /** Shown instead of a checkbox when the row can't be ticked. */
  locked?: ReactNode
  children: ReactNode
}) {
  if (props.locked)
    return (
      <li className="flex gap-3 bg-muted/40 p-4 sm:px-5">
        <span
          className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-full bg-score-strong/15 text-score-strong"
          aria-hidden
        >
          <Check className="size-3.5" />
        </span>
        <div className="min-w-0 flex-1 space-y-2">
          {props.children}
          <p className="text-xs font-medium text-muted-foreground">{props.locked}</p>
        </div>
      </li>
    )
  return (
    <li>
      <label
        className={cn(
          'flex cursor-pointer gap-3 p-4 transition-colors hover:bg-muted/50 sm:px-5',
          props.checked && 'bg-accent/50 hover:bg-accent/60',
        )}
      >
        <input
          type="checkbox"
          checked={props.checked}
          onChange={props.onToggle}
          aria-label={props.label}
          className="mt-0.5 size-5 shrink-0 cursor-pointer accent-primary"
        />
        <div className="min-w-0 flex-1 space-y-2">{props.children}</div>
      </label>
    </li>
  )
}
