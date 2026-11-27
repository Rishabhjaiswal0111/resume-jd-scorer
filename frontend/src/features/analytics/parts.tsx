import { AlertTriangle, ArrowRight, BellRing, Info } from 'lucide-react'
import { Link } from 'react-router'

import { Badge } from '@/components/ui/badge'
import { buttonVariants } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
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
  approve_prep: { tab: 'prep', label: 'Review & approve' },
  review_reports: { tab: 'prep', label: 'Review reports' },
  nudge_prep: { label: 'See candidates' },
  retry_checks: { label: 'Retry' },
  prep_off: { tab: 'prep', label: 'Prep settings' },
  no_resume: null,
}

const PREP: Record<
  PrepState,
  { label: string; tone: 'strong' | 'medium' | 'outline' | 'neutral' }
> = {
  shared: { label: 'Prep shared', tone: 'strong' },
  needs_approval: { label: 'Prep awaiting approval', tone: 'medium' },
  off: { label: 'Prep off', tone: 'outline' },
  not_ready: { label: 'Prep gathering', tone: 'neutral' },
}

export function PrepStateBadge({ state }: { state: PrepState }) {
  return <Badge tone={PREP[state].tone}>{PREP[state].label}</Badge>
}

/** The to-do list: urgent first, then the viewer's own jobs. */
export function ActionList({ actions, linkState }: { actions: ActionItem[]; linkState: NavState }) {
  if (!actions.length)
    return (
      <Card>
        <CardContent className="flex items-center gap-2 pt-4 text-sm text-muted-foreground sm:pt-6">
          <Info className="size-4" aria-hidden />
          Nothing needs your attention right now.
        </CardContent>
      </Card>
    )
  return (
    <ul className="grid gap-3 md:grid-cols-2">
      {actions.map((a, i) => {
        const tone = TONE[a.tone]
        const cta = CTA[a.kind]
        const href = a.job_id && cta ? `/jobs/${a.job_id}${cta.tab ? `?tab=${cta.tab}` : ''}` : null
        return (
          <li key={`${a.kind}-${a.job_id ?? 'all'}-${i}`}>
            <Card className={cn('h-full', a.tone === 'urgent' && 'border-destructive/40')}>
              <CardContent className="flex h-full flex-col gap-3 pt-4 sm:pt-5">
                <div className="flex items-start gap-3">
                  <tone.Icon
                    className={cn('mt-0.5 size-5 shrink-0', tone.className)}
                    aria-label={tone.label}
                    role="img"
                  />
                  <div className="min-w-0 space-y-1">
                    <p className="font-medium">{a.title}</p>
                    <p className="text-sm text-muted-foreground">{a.detail}</p>
                    {a.people.length > 0 && (
                      <p className="text-sm">
                        {a.people.join(', ')}
                        {a.count > a.people.length ? ` and ${a.count - a.people.length} more` : ''}
                      </p>
                    )}
                  </div>
                </div>
                <div className="mt-auto flex justify-end">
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
                </div>
              </CardContent>
            </Card>
          </li>
        )
      })}
    </ul>
  )
}
