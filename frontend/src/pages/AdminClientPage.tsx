import { useState, type FormEvent } from 'react'
import { useParams } from 'react-router'

import { BackLink } from '@/components/ui/back-link'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Field } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Stat } from '@/components/ui/stat'
import {
  planLabel,
  ROLE_LABEL,
  rupees,
  useClient,
  useClientAction,
  type ActionInput,
  type ClientDetail,
} from '@/features/admin/api'
import { HistoryItem, StatusBadge } from '@/features/admin/parts'
import { METER_LABEL } from '@/features/plans/api'
import { MeterBar, PlanError } from '@/features/plans/parts'
import { isNotFound } from '@/lib/api/client'
import { formatDate } from '@/lib/format'

type Action = ActionInput['action']

const ACTIONS: { value: Action; label: string; institute?: boolean }[] = [
  { value: 'extend_trial', label: 'Extend trial' },
  { value: 'start_trial', label: 'Start a new trial' },
  { value: 'end_trial', label: 'Stop the trial now' },
  { value: 'change_plan', label: 'Change plan' },
  { value: 'grant', label: 'Grant extra' },
  { value: 'override', label: 'Override a limit' },
  { value: 'clear_override', label: 'Clear an override' },
  { value: 'reset_usage', label: 'Reset this month' },
  { value: 'suspend', label: 'Suspend' },
  { value: 'resume', label: 'Resume' },
  { value: 'set_seats', label: 'Set seats', institute: true },
  { value: 'set_student_cap', label: 'Set checks per student', institute: true },
  { value: 'add_staff', label: 'Add a team account', institute: true },
  { value: 'new_code', label: 'New invite code', institute: true },
]

const PLANS = {
  institute: ['institute_trial', 'institute_standard', 'institute_intensive'],
  student: ['student_free', 'student_trial', 'student_standard', 'student_intensive'],
}
const METERS = {
  institute: ['match_check', 'publish'],
  student: ['job_added', 'open_search', 'recheck'],
}

function ActionForm({
  detail,
  kind,
  id,
}: {
  detail: ClientDetail
  kind: 'institute' | 'student'
  id: string
}) {
  const act = useClientAction(kind, id)
  const [action, setAction] = useState<Action>('extend_trial')
  const [reason, setReason] = useState('')
  const [planCode, setPlanCode] = useState(PLANS[kind][1])
  const [meter, setMeter] = useState(METERS[kind][0])
  const [number, setNumber] = useState('')
  const [name, setName] = useState('')
  const [until, setUntil] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')

  function submit(event: FormEvent) {
    event.preventDefault()
    const n = number ? Number(number) : undefined
    const body: ActionInput = { action, reason: reason.trim() }
    if (action === 'change_plan') Object.assign(body, { plan_code: planCode, seats: n })
    if (action === 'extend_trial') body.days = n ?? 15
    if (action === 'start_trial') body.days = n
    if (action === 'grant') Object.assign(body, { meter, qty: n })
    if (action === 'reset_usage') body.meter = meter
    if (action === 'override')
      Object.assign(body, { name, value: n, until: until ? new Date(until).toISOString() : null })
    if (action === 'clear_override') body.name = name
    if (action === 'set_seats') body.seats = n
    if (action === 'set_student_cap') body.cap = n ?? null // empty: no cap
    if (action === 'add_staff')
      Object.assign(body, { email, password, staff_name: name, role: 'recruiter' })
    act.mutate(body, { onSuccess: () => setReason('') })
  }

  const needs = {
    plan: action === 'change_plan',
    meter: action === 'grant' || action === 'reset_usage',
    number: [
      'change_plan',
      'extend_trial',
      'start_trial',
      'grant',
      'override',
      'set_seats',
      'set_student_cap',
    ].includes(action),
    name: ['override', 'clear_override', 'add_staff'].includes(action),
    until: action === 'override',
    staff: action === 'add_staff',
  }
  const numberLabel =
    action === 'extend_trial' || action === 'start_trial'
      ? 'Days'
      : action === 'grant'
        ? 'How many'
        : action === 'override'
          ? 'Value'
          : action === 'set_student_cap'
            ? 'Checks a month'
            : 'Seats'

  return (
    <form onSubmit={submit} className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      <Field id="act" label="Action">
        <Select
          className="w-full"
          id="act"
          value={action}
          onChange={(e) => setAction(e.target.value as Action)}
        >
          {ACTIONS.filter((a) => !a.institute || kind === 'institute').map((a) => (
            <option key={a.value} value={a.value}>
              {a.label}
            </option>
          ))}
        </Select>
      </Field>
      {needs.plan && (
        <Field id="act-plan" label="Plan">
          <Select
            className="w-full"
            id="act-plan"
            value={planCode}
            onChange={(e) => setPlanCode(e.target.value)}
          >
            {PLANS[kind].map((p) => (
              <option key={p} value={p}>
                {planLabel(p)}
              </option>
            ))}
          </Select>
        </Field>
      )}
      {needs.meter && (
        <Field id="act-meter" label="Meter">
          <Select
            className="w-full"
            id="act-meter"
            value={meter}
            onChange={(e) => setMeter(e.target.value)}
          >
            {METERS[kind].map((m) => (
              <option key={m} value={m}>
                {METER_LABEL[m] ?? m}
              </option>
            ))}
          </Select>
        </Field>
      )}
      {needs.name && (
        <Field id="act-name" label={needs.staff ? 'Their name' : 'Limit or feature'}>
          <Input
            id="act-name"
            list={needs.staff ? undefined : 'ent-names'}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <datalist id="ent-names">
            {[...Object.keys(detail.limits), ...Object.keys(detail.features), ...METERS[kind]].map(
              (k) => (
                <option key={k} value={k} />
              ),
            )}
          </datalist>
        </Field>
      )}
      {needs.number && (
        <Field
          id="act-number"
          label={numberLabel}
          optional={action === 'change_plan' || action === 'set_student_cap'}
        >
          <Input
            id="act-number"
            type="number"
            min={0}
            value={number}
            onChange={(e) => setNumber(e.target.value)}
          />
        </Field>
      )}
      {needs.until && (
        <Field id="act-until" label="Until" optional>
          <Input
            id="act-until"
            type="date"
            value={until}
            onChange={(e) => setUntil(e.target.value)}
          />
        </Field>
      )}
      {needs.staff && (
        <>
          <Field id="act-email" label="Email">
            <Input
              id="act-email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </Field>
          <Field id="act-password" label="Password">
            <Input
              id="act-password"
              type="password"
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
        </>
      )}
      <Field id="act-reason" label="Why" className="space-y-1.5 sm:col-span-2">
        <Input
          id="act-reason"
          required
          minLength={3}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
      </Field>
      <div className="space-y-2 sm:col-span-2">
        <Button type="submit" size="sm" pending={act.isPending} pendingText="Saving…">
          Apply
        </Button>
        <PlanError error={act.error} upgrade={false} />
      </div>
    </form>
  )
}

/** One client in the admin console: plan, usage, people, cost, actions, history. */
export function AdminClientPage() {
  const { kind = '', clientId = '' } = useParams()
  const client = useClient(kind, clientId)
  if (client.isPending) return <Skeleton className="h-64" />
  if (client.isError)
    return (
      <div className="space-y-4">
        <BackLink fallback={{ to: '/admin', label: 'Admin' }} />
        <EmptyState title={isNotFound(client.error) ? 'Client not found' : 'Couldn’t load'} />
      </div>
    )
  const d = client.data
  const r = d.row
  return (
    <div className="space-y-6">
      <BackLink fallback={{ to: '/admin', label: 'Admin' }} />
      <div className="space-y-1">
        <h1 className="flex flex-wrap items-center gap-2 text-2xl font-semibold">
          {r.name}
          <Badge tone="outline">
            {r.plan} v{r.plan_version}
          </Badge>
          <StatusBadge status={r.status} daysLeft={r.trial_days_left} />
        </h1>
        <p className="text-sm text-muted-foreground">
          {r.email ?? 'Institute'}
          {d.invite_code && ` · code ${d.invite_code}`}
          {r.trial_ends_at &&
            r.status === 'trial' &&
            ` · trial ends ${formatDate(r.trial_ends_at)}`}
        </p>
      </div>
      <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <Stat label="Booked this month" value={rupees(d.revenue_month_paise)} />
        {kind === 'institute' && (
          <Stat label="Students" value={`${d.students}${r.seats ? ` of ${r.seats}` : ''}`} />
        )}
        {kind === 'institute' && <Stat label="Programmes" value={d.programs} />}
        <Stat label="Last active" value={r.last_active ? formatDate(r.last_active) : '—'} />
      </dl>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">This period</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 pb-5">
            {d.meters.map((m) => (
              <MeterBar key={m.meter} meter={m} />
            ))}
            {d.per_student_cap && (
              <p className="text-sm text-muted-foreground">
                Each student: up to {d.per_student_cap} checks a month
              </p>
            )}
            {d.period_end && (
              <p className="text-xs text-muted-foreground">
                {d.period_start && formatDate(d.period_start)} – {formatDate(d.period_end)}
              </p>
            )}
            {Object.keys(d.overrides).length > 0 && (
              <p className="font-mono text-xs break-all text-muted-foreground">
                Overrides {JSON.stringify(d.overrides)}
              </p>
            )}
            {d.grants.map((g, i) => (
              <p key={i} className="text-xs text-muted-foreground">
                +{String(g.qty)} {METER_LABEL[String(g.meter)] ?? String(g.meter)}:{' '}
                {String(g.reason)}
              </p>
            ))}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Actions</CardTitle>
          </CardHeader>
          <CardContent className="pb-5">
            <ActionForm detail={d} kind={kind as 'institute' | 'student'} id={clientId} />
          </CardContent>
        </Card>
      </div>
      {d.staff.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Team</CardTitle>
          </CardHeader>
          <CardContent className="pb-5">
            <ul className="divide-y text-sm">
              {d.staff.map((s) => (
                <li key={s.id} className="flex justify-between gap-2 py-2">
                  <span className="truncate">
                    {s.name} <span className="text-muted-foreground">· {s.email}</span>
                  </span>
                  <span className="shrink-0 text-muted-foreground">
                    {ROLE_LABEL[s.role] ?? s.role}
                    {s.last_active && ` · ${formatDate(s.last_active)}`}
                  </span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Cost</CardTitle>
          </CardHeader>
          <CardContent className="pb-5 text-sm">
            {d.cost.length === 0 ? (
              <p className="text-muted-foreground">Nothing yet</p>
            ) : (
              <ul className="space-y-1">
                {d.cost.map((c) => (
                  <li key={c.month} className="flex justify-between">
                    <span>{c.month}</span>
                    <span className="text-muted-foreground tabular-nums">
                      {c.model_calls} calls · ${c.model_cost_usd.toFixed(2)} · {c.youtube_units} yt
                      · {c.open_search_credits} cr
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">History</CardTitle>
          </CardHeader>
          <CardContent className="pb-5 text-sm">
            {d.history.length === 0 ? (
              <p className="text-muted-foreground">No changes yet</p>
            ) : (
              <ul className="space-y-1.5">
                {d.history.map((h, i) => (
                  <li key={i}>
                    <HistoryItem row={h} />
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
