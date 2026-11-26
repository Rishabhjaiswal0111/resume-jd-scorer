import { formatSeconds } from '@/lib/format'

import type { SectionTime } from './api'
import { sectionLabel } from './labels'

/** Where the time on the page went, longest first. */
export function SectionBars({ sections }: { sections: SectionTime[] }) {
  if (!sections.length) return null
  const max = Math.max(...sections.map((s) => s.seconds))
  return (
    <ul className="space-y-2">
      {sections.map((s) => (
        <li
          key={`${s.section}|${s.topic ?? ''}`}
          className="grid grid-cols-[minmax(0,10rem)_1fr_auto] items-center gap-3 text-sm"
        >
          <span className="truncate" title={sectionLabel(s)}>
            {sectionLabel(s)}
          </span>
          <span className="h-2 overflow-hidden rounded-full bg-muted" aria-hidden>
            <span
              className="block h-full rounded-full bg-primary/70"
              style={{ width: `${Math.max(4, (100 * s.seconds) / max)}%` }}
            />
          </span>
          <span className="text-muted-foreground tabular-nums">{formatSeconds(s.seconds)}</span>
        </li>
      ))}
    </ul>
  )
}
