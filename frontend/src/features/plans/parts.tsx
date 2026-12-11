import { Link } from 'react-router'

import { ProgressBar } from '@/components/ui/progress'
import { formatDate } from '@/lib/format'

import { METER_LABEL, planProblem, type MeterView, type MyPlan } from './api'

/** "2 of 3 jobs left · Free" — one line next to the action it limits. */
export function MeterLine({ plan, meter }: { plan: MyPlan | undefined; meter: string }) {
  const m = plan?.meters.find((x) => x.meter === meter)
  if (!plan || !m || m.limit === null) return null
  const left = m.left ?? 0
  return (
    <p className="text-xs text-muted-foreground">
      {left} of {m.limit} left · {plan.plan}
      {left === 0 && m.resets_at && <> · resets {formatDate(m.resets_at)}</>}
      {left === 0 && (
        <>
          {' · '}
          <Link to="/my/plan" className="font-medium text-primary hover:underline">
            Upgrade
          </Link>
        </>
      )}
    </p>
  )
}

export function MeterBar({ meter }: { meter: MeterView }) {
  const label = METER_LABEL[meter.meter] ?? meter.meter
  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between gap-2 text-sm">
        <span>{label}</span>
        <span className="text-muted-foreground tabular-nums">
          {meter.used}
          {meter.limit !== null ? ` of ${meter.limit}` : ''}
        </span>
      </div>
      {meter.limit !== null && meter.limit > 0 && (
        <ProgressBar value={meter.used} max={meter.limit} label={label} />
      )}
    </div>
  )
}

/** An error as one line; a plan's answer (limit reached, not in plan) links to the plans. */
export function PlanError({ error, upgrade = true }: { error: unknown; upgrade?: boolean }) {
  if (!(error instanceof Error)) return null
  const problem = planProblem(error)
  const offer =
    upgrade &&
    problem !== null &&
    (problem.code === 'LIMIT_REACHED' || problem.code === 'FEATURE_NOT_IN_PLAN')
  return (
    <p role="alert" className="text-sm text-destructive">
      {error.message}
      {offer && (
        <>
          {' · '}
          <Link to="/my/plan" className="font-medium text-primary hover:underline">
            See plans
          </Link>
        </>
      )}
    </p>
  )
}
