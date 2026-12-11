import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Field } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Stat } from '@/components/ui/stat'
import {
  ROLE_LABEL,
  useOpsDaily,
  useOpsPerson,
  useOpsTrial,
  type ClientRow,
  type OpsDay,
  type OpsPerson,
  type OpsTrialInput,
} from '@/features/admin/api'
import { HistoryItem, StatusBadge } from '@/features/admin/parts'
import { METER_LABEL } from '@/features/plans/api'
import { PlanError } from '@/features/plans/parts'
import { formatDate, formatDateTime } from '@/lib/format'
import { useFromHere, type NavState } from '@/lib/navigation'

/** The Today tab of the admin console (docs/adr/0020): anyone by email, trials for any
 * email, and the day-by-day numbers. */

type TrialAction = OpsTrialInput['action']

const usd = (n: number) => `$${n < 1 ? n.toFixed(3) : n.toFixed(2)}`
const clientLink = (r: ClientRow) => `/admin/clients/${r.kind}/${r.id}`

const STOP_WORDS = {
  student: 'They move to Free. Nothing is deleted.',
  institute: 'The institute becomes read-only. Nothing is deleted.',
  offer: 'The offer is cancelled.',
}

/** What can be done to this person's trial now, or why nothing can. */
function trialChoices(p: OpsPerson): { actions: TrialAction[]; note: string | null } {
  if (p.target === 'none') return { actions: [], note: p.note }
  if (p.target === 'offer') {
    const open = p.offers.some((o) => !o.used_at && !o.cancelled_at)
    return { actions: open ? ['extend', 'end'] : ['start'], note: null }
  }
  const c = p.client
  if (!c) return { actions: [], note: null }
  if (c.status === 'trial') return { actions: ['extend', 'end'], note: null }
  if (c.status === 'suspended') return { actions: [], note: 'Suspended: resume it first' }
  if (c.status === 'active' && c.plan_code !== 'student_free')
    return { actions: [], note: 'On a paid plan' }
  return { actions: ['start'], note: null }
}

function TrialForm({ person }: { person: OpsPerson }) {
  const trial = useOpsTrial()
  const [days, setDays] = useState('')
  const [reason, setReason] = useState('')
  const { actions, note } = trialChoices(person)
  const open = person.offers.find((o) => !o.used_at && !o.cancelled_at)
  const name = person.account?.name ?? person.email
  const normalDays = person.target === 'institute' ? 30 : 7

  function send(action: TrialAction) {
    if (action === 'end' && person.target !== 'none') {
      const what = STOP_WORDS[person.target]
      if (!window.confirm(`Stop the trial for ${name} now? ${what}`)) return
    }
    trial.mutate(
      { email: person.email, action, reason: reason.trim(), days: days ? Number(days) : undefined },
      {
        onSuccess: () => {
          setReason('')
          setDays('')
        },
      },
    )
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    send(actions.includes('start') ? 'start' : 'extend')
  }

  if (actions.length === 0)
    return note ? <p className="text-sm text-muted-foreground">{note}</p> : null
  const ready = reason.trim().length >= 3
  const busy = (action: TrialAction) => trial.isPending && trial.variables?.action === action
  return (
    <form onSubmit={submit} className="space-y-3">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-[7rem_1fr]">
        <Field id="ops-days" label="Days">
          <Input
            id="ops-days"
            type="number"
            min={1}
            max={90}
            placeholder={actions.includes('start') ? String(normalDays) : undefined}
            value={days}
            onChange={(e) => setDays(e.target.value)}
          />
        </Field>
        <Field id="ops-reason" label="Why">
          <Input id="ops-reason" value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
      </div>
      <div className="flex flex-wrap gap-2">
        {actions.includes('start') && (
          <Button
            size="sm"
            type="submit"
            disabled={!ready || trial.isPending}
            pending={busy('start')}
            pendingText="Starting…"
          >
            {person.target === 'offer' ? 'Offer a trial' : 'Start trial'}
          </Button>
        )}
        {actions.includes('extend') && (
          <Button
            size="sm"
            type="submit"
            disabled={!ready || !days || trial.isPending}
            pending={busy('extend')}
            pendingText="Extending…"
          >
            Extend
          </Button>
        )}
        {actions.includes('end') && (
          <Button
            size="sm"
            type="button"
            variant="outline"
            disabled={!ready || trial.isPending}
            pending={busy('end')}
            pendingText="Stopping…"
            onClick={() => send('end')}
          >
            Stop trial
          </Button>
        )}
      </div>
      {person.target === 'offer' && (
        <p className="text-xs text-muted-foreground">
          {open
            ? `Offer: ${open.days} days, open until ${formatDate(open.expires_at)}`
            : 'No account yet: the trial starts when they sign up'}
        </p>
      )}
      <PlanError error={trial.error} upgrade={false} />
    </form>
  )
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h4 className="mb-1 font-medium">{title}</h4>
      <ul className="space-y-1">{children}</ul>
    </section>
  )
}

const None = () => <li className="text-muted-foreground">None</li>

function PersonCard({ email, from }: { email: string; from: NavState }) {
  const person = useOpsPerson(email)
  const card = useRef<HTMLDivElement>(null)
  useEffect(() => card.current?.scrollIntoView?.({ block: 'nearest' }), [email])
  if (person.isPending) return <Skeleton className="h-40" />
  if (person.isError) return <PlanError error={person.error} upgrade={false} />
  const p = person.data
  const a = p.account
  const c = p.client
  const byMeter = new Map<string, number>()
  for (const u of p.usage) byMeter.set(u.meter, (byMeter.get(u.meter) ?? 0) + u.count)
  const month = p.cost[0]
  const where = a?.institute ?? a?.college
  return (
    <Card ref={card}>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2 text-base">
          {c?.kind === 'student' ? (
            <Link to={clientLink(c)} state={from} className="hover:text-primary">
              {a?.name}
            </Link>
          ) : (
            (a?.name ?? p.email)
          )}
          <Badge tone="outline">{a ? (ROLE_LABEL[a.role] ?? a.role) : 'no account'}</Badge>
          {a?.role === 'candidate' && !a.verified && (
            <Badge tone="outline">email not confirmed</Badge>
          )}
          {c && <StatusBadge status={c.status} daysLeft={c.trial_days_left} />}
        </CardTitle>
        {a && (
          <p className="text-sm text-muted-foreground">
            {a.email}
            {c?.kind === 'institute' ? (
              <>
                {' · '}
                <Link to={clientLink(c)} state={from} className="hover:text-primary">
                  {c.name}
                </Link>
              </>
            ) : (
              where && ` · ${where}`
            )}
            {c && ` · ${c.plan}`}
            {` · joined ${formatDate(a.created_at)}`}
            {a.last_active && ` · active ${formatDate(a.last_active)}`}
          </p>
        )}
      </CardHeader>
      <CardContent className="space-y-4 pb-5">
        {a && (
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Stat label="Jobs" value={p.jobs} />
            <Stat label="Used, 30 days" value={p.usage.reduce((n, u) => n + u.count, 0)} />
            <Stat label="Model calls, month" value={month?.model_calls ?? 0} />
            <Stat label="Model cost, month" value={usd(month?.model_cost_usd ?? 0)} />
          </dl>
        )}
        <TrialForm person={p} />
        <details className="text-sm">
          <summary className="cursor-pointer text-muted-foreground">Details</summary>
          <div className="mt-3 grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Section title="Used, last 30 days">
              {[...byMeter.entries()].map(([m, n]) => (
                <li key={m} className="flex justify-between">
                  <span>{METER_LABEL[m] ?? m}</span>
                  <span className="tabular-nums">{n}</span>
                </li>
              ))}
              {byMeter.size === 0 && <None />}
            </Section>
            <Section title="Emails sent">
              {p.emails.map((e, i) => (
                <li key={i} className="flex justify-between gap-2">
                  <span className="truncate">{e.template.replaceAll('_', ' ')}</span>
                  <span
                    className={`shrink-0 ${e.status === 'failed' ? 'text-destructive' : 'text-muted-foreground'}`}
                  >
                    {e.status} · {formatDateTime(e.at)}
                  </span>
                </li>
              ))}
              {p.emails.length === 0 && <None />}
            </Section>
            <Section title="Trial offers">
              {p.offers.map((o) => (
                <li key={o.id}>
                  <span className="font-medium">{o.days} days</span>
                  <span className="text-muted-foreground">
                    {' · '}
                    {o.used_at
                      ? `used ${formatDate(o.used_at)}`
                      : o.cancelled_at
                        ? 'stopped'
                        : `open until ${formatDate(o.expires_at)}`}
                    {` · ${o.reason}`}
                  </span>
                </li>
              ))}
              {p.offers.length === 0 && <None />}
            </Section>
            <Section title="History">
              {p.history.map((h, i) => (
                <li key={i}>
                  <HistoryItem row={h} />
                </li>
              ))}
              {p.history.length === 0 && <None />}
            </Section>
          </div>
        </details>
      </CardContent>
    </Card>
  )
}

type Column = { key: string; label: string; value: (d: OpsDay) => number }
const COLUMNS: Column[] = [
  { key: 'signups', label: 'Sign-ups', value: (d) => d.signups },
  { key: 'via', label: 'Via inst.', value: (d) => d.institute_students },
  { key: 'verified', label: 'Confirmed', value: (d) => d.verified },
  { key: 'active', label: 'Active', value: (d) => d.active },
  { key: 'tin', label: 'Trials in', value: (d) => d.trials_started },
  { key: 'tout', label: 'Trials out', value: (d) => d.trials_ended },
  { key: 'paid', label: 'New paying', value: (d) => d.paid_started },
  { key: 'inst', label: 'Institutes', value: (d) => d.institutes },
  { key: 'jobs', label: 'Jobs', value: (d) => d.jobs_added },
  { key: 'checks', label: 'Checks', value: (d) => d.match_checks },
  { key: 'search', label: 'Search', value: (d) => d.open_search },
  { key: 'calls', label: 'Model calls', value: (d) => d.model_calls },
  { key: 'cost', label: 'Cost', value: (d) => d.model_cost_usd },
  { key: 'errors', label: 'Errors', value: (d) => d.model_errors + d.emails_failed },
]
const cell = (c: Column, row: OpsDay) => (c.key === 'cost' ? usd(c.value(row)) : c.value(row))

function DayTable({ days }: { days: OpsDay[] }) {
  return (
    <>
      <div className="hidden overflow-x-auto md:block">
        <table className="w-full text-sm tabular-nums">
          <thead className="text-xs text-muted-foreground">
            <tr>
              <th className="py-1 pr-3 text-left font-normal">Day</th>
              {COLUMNS.map((c) => (
                <th
                  key={c.key}
                  className="px-2 py-1 text-right font-normal whitespace-nowrap"
                  title={c.key === 'errors' ? 'Failed model calls and emails' : undefined}
                >
                  {c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y">
            {days.map((row) => (
              <tr key={row.day}>
                <td className="py-1 pr-3 whitespace-nowrap">{formatDate(row.day)}</td>
                {COLUMNS.map((c) => (
                  <td
                    key={c.key}
                    className={`px-2 py-1 text-right ${c.value(row) === 0 ? 'text-muted-foreground' : ''}`}
                  >
                    {cell(c, row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="divide-y text-sm md:hidden">
        {days.map((row) => {
          const busy = COLUMNS.filter((c) => c.key !== 'cost' && c.value(row) > 0)
          return (
            <li key={row.day} className="py-2">
              <p className="font-medium">{formatDate(row.day)}</p>
              <p className="text-muted-foreground tabular-nums">
                {busy.length === 0
                  ? 'Nothing'
                  : busy.map((c) => `${c.label} ${c.value(row)}`).join(' · ')}
              </p>
            </li>
          )
        })}
      </ul>
    </>
  )
}

function FollowUp({
  title,
  rows,
  onPick,
  from,
  trial = false,
}: {
  title: string
  rows: ClientRow[]
  onPick: (email: string) => void
  from: NavState
  trial?: boolean
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{title}</CardTitle>
      </CardHeader>
      <CardContent className="pb-5 text-sm">
        <ul className="space-y-1">
          {rows.slice(0, 20).map((r) => (
            <li key={`${r.kind}-${r.id}`} className="flex justify-between gap-2">
              {r.email ? (
                <PickButton onClick={() => onPick(r.email ?? '')}>{r.name}</PickButton>
              ) : (
                <Link to={clientLink(r)} state={from} className="truncate hover:text-primary">
                  {r.name}
                </Link>
              )}
              <span className="shrink-0 text-muted-foreground">
                {trial && r.trial_ends_at ? formatDate(r.trial_ends_at) : r.plan}
              </span>
            </li>
          ))}
          {rows.length === 0 && <None />}
        </ul>
      </CardContent>
    </Card>
  )
}

function PickButton({ onClick, children }: { onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      className="truncate rounded-sm text-left hover:text-primary focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      onClick={onClick}
    >
      {children}
    </button>
  )
}

function Daily({ onPick, from }: { onPick: (email: string) => void; from: NavState }) {
  const daily = useOpsDaily(14)
  if (daily.isPending) return <Skeleton className="h-64" />
  if (daily.isError) return <PlanError error={daily.error} upgrade={false} />
  const d = daily.data
  const today = d.days[0]
  if (!today) return null
  return (
    <div className="space-y-6">
      <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
        <Stat label="Sign-ups today" value={today.signups + today.institute_students} />
        <Stat label="Active today" value={today.active} />
        <Stat label="Jobs added" value={today.jobs_added} />
        <Stat label="Match checks" value={today.match_checks} />
        <Stat label="Model cost" value={usd(today.model_cost_usd)} />
        <Stat label="Errors" value={today.model_errors + today.emails_failed} />
      </dl>
      <Card>
        <CardHeader>
          <CardTitle className="text-base">By day</CardTitle>
        </CardHeader>
        <CardContent className="pb-5">
          <DayTable days={d.days} />
        </CardContent>
      </Card>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <FollowUp
          title="Trials ending in 3 days"
          rows={d.trials_ending}
          onPick={onPick}
          from={from}
          trial
        />
        <FollowUp title="New this week" rows={d.new_clients} onPick={onPick} from={from} />
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Email not confirmed</CardTitle>
          </CardHeader>
          <CardContent className="pb-5 text-sm">
            <ul className="space-y-1">
              {d.unverified.map((u) => (
                <li key={u.id} className="flex justify-between gap-2">
                  <PickButton onClick={() => onPick(u.email)}>{u.email}</PickButton>
                  <span className="shrink-0 text-muted-foreground">{formatDate(u.created_at)}</span>
                </li>
              ))}
              {d.unverified.length === 0 && <None />}
            </ul>
          </CardContent>
        </Card>
      </div>
      <p className="text-xs text-muted-foreground">Days in {d.timezone}</p>
    </div>
  )
}

export function Ops() {
  const from = useFromHere('Today')
  const [typed, setTyped] = useState('')
  const [email, setEmail] = useState('')

  function pick(next: string) {
    const clean = next.trim().toLowerCase()
    setTyped(clean)
    setEmail(clean)
  }

  return (
    <div className="space-y-6">
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          pick(typed)
        }}
      >
        <Input
          type="email"
          className="w-full sm:w-72"
          aria-label="Email"
          placeholder="Any email"
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
        />
        <Button size="sm" type="submit" variant="outline" disabled={!typed.includes('@')}>
          Look up
        </Button>
      </form>
      {email && <PersonCard key={email} email={email} from={from} />}
      <Daily onPick={pick} from={from} />
    </div>
  )
}
