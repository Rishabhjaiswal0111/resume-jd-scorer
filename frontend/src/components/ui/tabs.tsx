import type { ReactNode } from 'react'

import { cn } from '@/lib/utils'

/** Page-level tabs (underline style). Panels are rendered by the caller.
 *  Labels never wrap: give a `shortLabel` when a long one would not fit on a phone.
 *  `end`: controls shown at the right of the tab row (e.g. a sync button).
 *  On a narrow screen the tab row scrolls sideways rather than widening the page. */
export function Tabs<T extends string>(props: {
  label: string
  value: T
  tabs: { value: T; label: string; shortLabel?: string; count?: number }[]
  onChange: (value: T) => void
  end?: ReactNode
}) {
  return (
    <div className="flex items-center border-b">
      {/* Too many tabs for a phone: the row scrolls, the page never does. */}
      <div
        role="tablist"
        aria-label={props.label}
        className="flex min-w-0 [scrollbar-width:none] overflow-x-auto sm:gap-1"
      >
        {props.tabs.map((tab) => {
          const active = tab.value === props.value
          return (
            <button
              key={tab.value}
              type="button"
              role="tab"
              id={`tab-${tab.value}`}
              aria-selected={active}
              aria-controls={`panel-${tab.value}`}
              onClick={() => props.onChange(tab.value)}
              className={cn(
                '-mb-px flex shrink-0 items-center gap-1.5 border-b-2 px-2 py-2 text-sm font-medium whitespace-nowrap transition-colors sm:gap-2 sm:px-3',
                active
                  ? 'border-primary text-foreground'
                  : 'border-transparent text-muted-foreground hover:text-foreground',
              )}
            >
              {tab.shortLabel ? (
                <>
                  <span className="sm:hidden">{tab.shortLabel}</span>
                  <span className="hidden sm:inline">{tab.label}</span>
                </>
              ) : (
                tab.label
              )}
              {tab.count !== undefined && (
                <span className="rounded-full bg-muted px-1.5 text-xs text-muted-foreground tabular-nums">
                  {tab.count}
                </span>
              )}
            </button>
          )
        })}
      </div>
      {props.end && <div className="ml-auto flex items-center gap-2 pb-1">{props.end}</div>}
    </div>
  )
}
