import { ChevronRight } from 'lucide-react'

import { Card } from '@/components/ui/card'
import { formatSeconds } from '@/lib/format'
import { cn } from '@/lib/utils'

import type { ProgramRow } from './api'

/** Programmes side by side: how many, how they matched, and how many prepared (the bar:
 * applications whose prep was opened). A row opens its students when `onSelect` is set. */
export function ProgramTable({
  rows,
  people,
  selected,
  onSelect,
}: {
  rows: ProgramRow[]
  /** "students" on the team page, "applied" on a job. */
  people: 'students' | 'applied'
  selected?: string | null
  onSelect?: (programId: string | null) => void
}) {
  return (
    <Card>
      <ul className="divide-y">
        {rows.map((r) => {
          const key = r.program_id ?? 'none'
          const share = r.applications ? r.opened / r.applications : 0
          const body = (
            <>
              <div className="min-w-0 flex-1">
                <p className="font-medium sm:truncate">{r.name}</p>
                <p className="text-xs text-muted-foreground">
                  {people === 'students'
                    ? `${r.students} student${r.students === 1 ? '' : 's'} · ${r.applications} applied`
                    : `${r.applications} applied`}
                  {r.avg_score ? ` · avg ${r.avg_score}` : ''}
                  {r.good_fits ? ` · ${r.good_fits} good` : ''}
                </p>
              </div>
              <div className="w-full shrink-0 space-y-1 sm:w-56">
                <p className="text-xs text-muted-foreground">
                  {r.applications
                    ? `Prep: ${r.opened} of ${r.applications} opened${r.active_seconds ? ` · ${formatSeconds(r.active_seconds)}` : ''}`
                    : 'No applications'}
                </p>
                <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                  <div
                    className="h-full rounded-full bg-primary"
                    style={{ width: `${Math.round(share * 100)}%` }}
                  />
                </div>
              </div>
              {onSelect && (
                <ChevronRight
                  className="hidden size-4 shrink-0 text-muted-foreground sm:block"
                  aria-hidden
                />
              )}
            </>
          )
          return (
            <li key={key}>
              {onSelect ? (
                <button
                  type="button"
                  onClick={() => onSelect(r.program_id)}
                  aria-pressed={selected === key}
                  className={cn(
                    'flex w-full flex-col gap-2 px-4 py-3 text-left text-sm hover:bg-muted/40 sm:flex-row sm:items-center sm:gap-3',
                    selected === key && 'bg-muted/60',
                  )}
                >
                  {body}
                </button>
              ) : (
                <div className="flex flex-col gap-2 px-4 py-3 text-sm sm:flex-row sm:items-center sm:gap-3">
                  {body}
                </div>
              )}
            </li>
          )
        })}
      </ul>
    </Card>
  )
}
