import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Field } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Stat } from '@/components/ui/stat'
import {
  useOpsDaily,
  useOpsPerson,
  useOpsTrial,
  type ClientRow,
  type OpsDay,
  type OpsPerson,
  type OpsTrialInput,
} from '@/features/admin/api'
import { METER_LABEL } from '@/features/plans/api'
import { formatDate, formatDateTime } from '@/lib/format'

/** The ops tab of the admin console (docs/adr/0020). */

const usd = (n: number) => `$${n < 1 ? n.toFixed(3) : n.toFixed(2)}`

function Alert({ error }: { error: Error | null }) {
  if (!error) return null
  return (
    <p role="alert" className="text-sm text-destructive">
      {error.message}
    </p>
  )
}

function clientLink(r: ClientRow) {
  return `/admin/clients/${r.kind}/${r.id}`
}

function TrialForm({ person }: { person: OpsPerson }) {
  const trial = useOpsTrial()
  const [days, setDays] = useState('')
  const [reason, setReason] = useState('')
  const open = person.offers.find((o) => !o.used_at && !o.cancelled_at)

  function send(action: OpsTrialInput['action']) {
    trial.mutate(
      {
        email: person.email,
        action,
        reason: reason.trim(),
        days: days ? Number(days) : undefined,
      },
      { onSuccess: () => setReason('') },
    )
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    send('start')
  }

  if (person.target === 'none')
    return <p className="text-sm text-muted-foreground">{person.note}</p>
  const ready = reason.trim().length >= 3 && !trial.isPending
  return (
    <form onSubmit={submit} className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-[6rem_1fr]">
        <Field id="ops-days" label="Days">
          <Input
            id="ops-days"
            type="number"
            min={1}
            max={90}
            value={days}
            onChange={(e) => setDays(e.target.value)}
          />
        </Field>
        <Field id="ops-reason" label="Reason">
          <Input
            id="ops-reason"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            required
          />
        </Field>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" type="submit" disabled={!ready}>
          {person.target === 'offer' ? 'Offer a trial' : 'Start trial'}
        </Button>
        <Button
          size="sm"
          type="button"
          variant="outline"
          disabled={!ready || !days}
          onClick={() => send('extend')}
        >
          Extend
        </Button>
        <Button
          size="sm"
          type="button"
          variant="outline"
          disabled={!ready}
          onClick={() => send('end')}
        >
          Stop trial
        </Button>
      </div>
      {person.target === 'offer' && (
        <p className="text-xs text-muted-foreground">
          {open
            ? `Offer: ${open.days} days, open until ${formatDate(open.expires_at)}`
            : 'No account yet: the trial starts when they sign up'}
        </p>
      )}
      <Alert error={trial.error} />
    </form>
  )
}

function PersonCard({ email }: { email: string }) {
  const person = useOpsPerson(email)
  if (person.isPending) return <Skeleton className="h-40" />
  if (person.isError) return <Alert error={person.error} />
  const p = person.data
  const a = p.account
  const c = p.client
  const byMeter = new Map<string, number>()
  for (const u of p.usage) byMeter.set(u.meter, (byMeter.get(u.meter) ?? 0) + u.count)
  const month = p.cost[0]
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2 text-base">
          {a ? a.name : p.email}
          {a && <Badge tone="outline">{a.role === 'candidate' ? 'student' : a.role}</Badge>}
          {a && !a.verified && <Badge tone="danger">email not confirmed</Badge>}
          {!a && <Badge tone="outline">no account</Badge>}
          {c && (
            <Badge
              tone={c.status === 'trial' ? 'accent' : c.status === 'active' ? 'strong' : 'outline'}
            >
              {c.plan} · {c.status}
              {c.status === 'trial' && c.trial_days_left !== null && ` · ${c.trial_days_left}d`}
            </Badge>
          )}
        </CardTitle>
        {a && (
          <p className="text-xs text-muted-foreground">
            {a.email}
            {a.institute ? ` · ${a.institute}` : a.college ? ` · ${a.college}` : ''}
            {` · joined ${formatDate(a.created_at)}`}
            {a.last_active && ` · active ${formatDate(a.last_active)}`}
            {c && (
              <>
                {' · '}
                <Link to={clientLink(c)} className="underline hover:text-primary">
                  {c.kind === 'institute' ? 'open institute' : 'open client'}
                </Link>
              </>
            )}
          </p>
        )}
      </CardHeader>
      <CardContent className="space-y-4 pb-5">
        {a && (
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Stat label="Jobs" value={p.jobs} />
            <Stat label="Used, 30 days" value={[...byMeter.values()].reduce((n, v) => n + v, 0)} />
            <Stat label="Model calls, month" value={month?.model_calls ?? 0} />
            <Stat label="Model cost, month" value={usd(month?.model_cost_usd ?? 0)} />
          </dl>
        )}
        <TrialForm person={p} />
        <details className="text-sm">
          <summary className="cursor-pointer text-muted-foreground">Details</summary>
          <div className="mt-3 grid gap-4 sm:grid-cols-2">
            <section>
              <h4 className="mb-1 font-medium">Used, last 30 days</h4>
              <ul className="space-y-0.5">
                {[...byMeter.entries()].map(([m, n]) => (
                  <li key={m} className="flex justify-between">
                    <span>{METER_LABEL[m] ?? m}</span>
                    <span className="tabular-nums">{n}</span>
                  </li>
                ))}
                {byMeter.size === 0 && <li className="text-muted-foreground">Nothing</li>}
              </ul>
            </section>
            <section>
              <h4 className="mb-1 font-medium">Emails sent</h4>
              <ul className="space-y-0.5">
                {p.emails.map((e) => (
                  <li key={e.at} className="flex justify-between gap-2">
                    <span className="truncate">{e.template}</span>
                    <span className={e.status === 'failed' ? 'text-destructive' : ''}>
                      {e.status} · {formatDateTime(e.at)}
                    </span>
                  </li>
                ))}
                {p.emails.length === 0 && <li className="text-muted-foreground">None</li>}
              </ul>
            </section>
            <section>
              <h4 className="mb-1 font-medium">Trial offers</h4>
              <ul className="space-y-0.5">
                {p.offers.map((o) => (
                  <li key={o.id}>
                    {o.days} days ·{' '}
                    {o.used_at
                      ? `used ${formatDate(o.used_at)}`
                      : o.cancelled_at
                        ? 'stopped'
                        : `open until ${formatDate(o.expires_at)}`}
                    <span className="text-muted-foreground"> · {o.reason}</span>
                  </li>
                ))}
                {p.offers.length === 0 && <li className="text-muted-foreground">None</li>}
              </ul>
            </section>
            <section>
              <h4 className="mb-1 font-medium">History</h4>
              <ul className="space-y-0.5">
                {p.history.map((h) => (
                  <li key={`${h.at}-${h.action}`}>
                    {h.action.replace('client.', '').replace('_', ' ')}
                    <span className="text-muted-foreground">
                      {' '}
                      · {formatDate(h.at)} · {h.reason}
                    </span>
                  </li>
                ))}
                {p.history.length === 0 && <li className="text-muted-foreground">None</li>}
              </ul>
            </section>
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
  { key: 'paid', label: 'Paid', value: (d) => d.paid_started },
  { key: 'inst', label: 'Institutes', value: (d) => d.institutes },
  { key: 'jobs', label: 'Jobs', value: (d) => d.jobs_added },
  { key: 'checks', label: 'Checks', value: (d) => d.match_checks },
  { key: 'search', label: 'Search', value: (d) => d.open_search },
  { key: 'calls', label: 'Model calls', value: (d) => d.model_calls },
  { key: 'cost', label: 'Cost', value: (d) => d.model_cost_usd },
  { key: 'errors', label: 'Errors', value: (d) => d.model_errors + d.emails_failed },
]

function Daily({ onPick }: { onPick: (email: string) => void }) {
  const daily = useOpsDaily(14)
  if (daily.isPending) return <Skeleton className="h-64" />
  if (daily.isError) return <Alert error={daily.error} />
  const d = daily.data
  const today = d.days[0]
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
        <CardContent className="overflow-x-auto pb-5">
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
              {d.days.map((row) => (
                <tr key={row.day}>
                  <td className="py-1 pr-3 whitespace-nowrap">{formatDate(row.day)}</td>
                  {COLUMNS.map((c) => {
                    const v = c.value(row)
                    return (
                      <td
                        key={c.key}
                        className={`px-2 py-1 text-right ${v === 0 ? 'text-muted-foreground' : ''}`}
                      >
                        {c.key === 'cost' ? usd(v) : v}
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>
      <div className="grid gap-4 lg:grid-cols-3">
        <FollowUp title="Trials ending in 3 days" rows={d.trials_ending} onPick={onPick} trial />
        <FollowUp title="New this week" rows={d.new_clients} onPick={onPick} />
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Email not confirmed</CardTitle>
          </CardHeader>
          <CardContent className="pb-5 text-sm">
            <ul className="space-y-1">
              {d.unverified.map((u) => (
                <li key={u.id} className="flex justify-between gap-2">
                  <button
                    type="button"
                    className="truncate text-left hover:text-primary"
                    onClick={() => onPick(u.email)}
                  >
                    {u.email}
                  </button>
                  <span className="shrink-0 text-muted-foreground">{formatDate(u.created_at)}</span>
                </li>
              ))}
              {d.unverified.length === 0 && <li className="text-muted-foreground">None</li>}
            </ul>
          </CardContent>
        </Card>
      </div>
      <p className="text-xs text-muted-foreground">Days in {d.timezone}</p>
    </div>
  )
}

function FollowUp({
  title,
  rows,
  onPick,
  trial = false,
}: {
  title: string
  rows: ClientRow[]
  onPick: (email: string) => void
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
                <button
                  type="button"
                  className="truncate text-left hover:text-primary"
                  onClick={() => onPick(r.email ?? '')}
                >
                  {r.name}
                </button>
              ) : (
                <Link to={clientLink(r)} className="truncate hover:text-primary">
                  {r.name}
                </Link>
              )}
              <span className="shrink-0 text-muted-foreground">
                {trial && r.trial_ends_at ? formatDate(r.trial_ends_at) : r.plan}
              </span>
            </li>
          ))}
          {rows.length === 0 && <li className="text-muted-foreground">None</li>}
        </ul>
      </CardContent>
    </Card>
  )
}

export function Ops() {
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
          className="w-72"
          aria-label="Email"
          placeholder="Any email"
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
        />
        <Button size="sm" type="submit" disabled={!typed.includes('@')}>
          Look up
        </Button>
      </form>
      {email && <PersonCard key={email} email={email} />}
      <Daily onPick={pick} />
    </div>
  )
}
