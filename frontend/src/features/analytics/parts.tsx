import { AlertTriangle, ArrowRight, BellRing, Info } from 'lucide-react'
import { Link } from 'react-router'

import { Badge } from '@/components/ui/badge'
import { buttonVariants } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import type { NavState } from '@/lib/navigation'
import { cn } from '@/lib/utils'

import type { ActionItem, PrepState } from './api'

const TONE = {
  urgent: { Icon: AlertTriangle, className: 'text-destructive', label: 'Urgent' },
  attention: { Icon: BellRing, className: 'text-score-medium', label: 'Needs attention' },
  info: { Icon: Info, className: 'text-muted-foreground', label: 'For information' },
} as const

/** Where an action is done, and what the button says. */
const CTA: Record<ActionItem['kind'], { tab?: string; label: string } | null> = {
  approve_prep: { tab: 'prep', label: 'Approve' },
  review_reports: { tab: 'prep', label: 'Review' },
  nudge_prep: { label: 'Open' },
  retry_checks: { label: 'Retry' },
  prep_off: { tab: 'prep', label: 'Settings' },
  no_resume: null,
}

const PREP: Record<
  PrepState,
  { label: string; tone: 'strong' | 'medium' | 'outline' | 'neutral' }
> = {
  shared: { label: 'Prep shared', tone: 'strong' },
  needs_approval: { label: 'Prep to approve', tone: 'medium' },
  off: { label: 'Prep off', tone: 'outline' },
  not_ready: { label: 'Prep gathering', tone: 'neutral' },
}

export function PrepStateBadge({ state }: { state: PrepState }) {
  return <Badge tone={PREP[state].tone}>{PREP[state].label}</Badge>
}

/** The to-do list, one row each: what, on which job, who; the button opens the place to
 * do it (the viewer's own jobs) or says whose job it is. Urgent first. */
export function ActionList({ actions, linkState }: { actions: ActionItem[]; linkState: NavState }) {
  if (!actions.length)
    return (
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <Info className="size-4" aria-hidden />
        Nothing to do right now.
      </p>
    )
  return (
    <Card>
      <ul className="divide-y">
        {actions.map((a, i) => {
          const tone = TONE[a.tone]
          const cta = CTA[a.kind]
          const href =
            a.job_id && cta ? `/jobs/${a.job_id}${cta.tab ? `?tab=${cta.tab}` : ''}` : null
          const people =
            a.people.join(', ') +
            (a.count > a.people.length && a.people.length ? ` +${a.count - a.people.length}` : '')
          return (
            <li
              key={`${a.kind}-${a.job_id ?? 'all'}-${i}`}
              className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3"
              title={a.detail}
            >
              <tone.Icon
                className={cn('size-5 shrink-0', tone.className)}
                aria-label={tone.label}
                role="img"
              />
              <div className="min-w-0 flex-1">
                <p className="text-sm">
                  <span className="font-medium">{a.title}</span>
                  {a.job_title && <span className="text-muted-foreground"> · {a.job_title}</span>}
                </p>
                {people && <p className="truncate text-xs text-muted-foreground">{people}</p>}
              </div>
              {href && a.mine ? (
                <Link
                  to={href}
                  state={linkState}
                  className={buttonVariants({
                    size: 'sm',
                    variant: a.tone === 'urgent' ? 'default' : 'outline',
                  })}
                >
                  {cta?.label}
                  <ArrowRight aria-hidden />
                </Link>
              ) : a.owner && !a.mine ? (
                <span className="text-xs text-muted-foreground">{a.owner}&apos;s job</span>
              ) : null}
            </li>
          )
        })}
      </ul>
    </Card>
  )
}
