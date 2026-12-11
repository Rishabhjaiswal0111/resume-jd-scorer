import { useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Field } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { PageHeader } from '@/components/ui/page-header'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Stat } from '@/components/ui/stat'
import { Tabs } from '@/components/ui/tabs'
import {
  CONTROL_LABEL,
  rupees,
  useAdminAnalytics,
  useAdminHistory,
  useClients,
  useControls,
  useMovePlan,
  useNewInstitute,
  useNewPlanVersion,
  usePlans,
  useSetControl,
  type ClientRow,
  type PlanRow,
} from '@/features/admin/api'
import { Ops } from '@/pages/AdminOpsTab'
import { METER_LABEL } from '@/features/plans/api'
import { PlanError } from '@/features/plans/parts'
import { formatDate, formatDateTime } from '@/lib/format'

type Tab = 'ops' | 'clients' | 'analytics' | 'plans' | 'controls' | 'history'
const TABS: Tab[] = ['ops', 'clients', 'analytics', 'plans', 'controls', 'history']
const STATUS_TONE = {
  trial: 'accent',
  active: 'strong',
  suspended: 'danger',
  ended: 'outline',
} as const

function Usage({ row }: { row: ClientRow }) {
  const m = row.main_meter
  if (!m) return null
  return (
    <span className={row.at_limit.length ? 'text-destructive' : 'text-muted-foreground'}>
      {m.used}
      {m.limit !== null && ` / ${m.limit}`}
    </span>
  )
}

function NewInstituteForm({ onDone }: { onDone: () => void }) {
  const add = useNewInstitute()
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [reason, setReason] = useState('')
  function submit(event: FormEvent) {
    event.preventDefault()
    add.mutate(
      {
        name: name.trim(),
        plan_code: 'institute_trial',
        admin_email: email.trim() || null,
        admin_password: password || null,
        reason: reason.trim() || null,
      },
      { onSuccess: onDone },
    )
  }
  return (
    <Card>
      <CardContent className="pt-4">
        <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2">
          <Field id="ni-name" label="Institute">
            <Input
              id="ni-name"
              required
              minLength={2}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <Field id="ni-reason" label="Note" optional>
            <Input id="ni-reason" value={reason} onChange={(e) => setReason(e.target.value)} />
          </Field>
          <Field id="ni-email" label="Their admin's email" optional>
            <Input
              id="ni-email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </Field>
          <Field id="ni-password" label="Their admin's password" optional>
            <Input
              id="ni-password"
              type="password"
              minLength={8}
              required={Boolean(email)}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
          <div className="space-y-2 sm:col-span-2">
            <Button type="submit" size="sm" pending={add.isPending} pendingText="Creating…">
              Start a 30-day trial
            </Button>
            <PlanError error={add.error} upgrade={false} />
          </div>
        </form>
      </CardContent>
    </Card>
  )
}

function Clients() {
  const [kind, setKind] = useState('')
  const [status, setStatus] = useState('')
  const [q, setQ] = useState('')
  const [atLimit, setAtLimit] = useState(false)
  const [free, setFree] = useState(false)
  const [adding, setAdding] = useState(false)
  const clients = useClients({
    kind: kind || undefined,
    status: status || undefined,
    q: q.trim() || undefined,
    at_limit: atLimit || undefined,
    include_free: free || undefined,
  })
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-2">
        <Select
          aria-label="Kind"
          className="w-auto"
          value={kind}
          onChange={(e) => setKind(e.target.value)}
        >
          <option value="">Everyone</option>
          <option value="institute">Institutes</option>
          <option value="student">Students</option>
        </Select>
        <Select
          aria-label="Status"
          className="w-auto"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
        >
          <option value="">Any status</option>
          <option value="trial">Trial</option>
          <option value="active">Active</option>
          <option value="suspended">Suspended</option>
          <option value="ended">Ended</option>
        </Select>
        <Input
          type="search"
          className="w-48"
          aria-label="Search clients"
          placeholder="Name, email, college…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <label className="flex items-center gap-1.5 text-sm">
          <input type="checkbox" checked={atLimit} onChange={(e) => setAtLimit(e.target.checked)} />
          Hit a limit
        </label>
        <label className="flex items-center gap-1.5 text-sm">
          <input type="checkbox" checked={free} onChange={(e) => setFree(e.target.checked)} />
          Free students
        </label>
        <Button size="sm" className="ml-auto" onClick={() => setAdding(!adding)}>
          {adding ? 'Cancel' : 'New institute'}
        </Button>
      </div>
      {adding && <NewInstituteForm onDone={() => setAdding(false)} />}
      {clients.isPending && <Skeleton className="h-48" />}
      {clients.isError && (
        <p role="alert" className="text-sm text-destructive">
          {clients.error.message}
        </p>
      )}
      {clients.data && clients.data.rows.length === 0 && <EmptyState title="No clients match" />}
      {clients.data && clients.data.rows.length > 0 && (
        <Card>
          <ul className="divide-y">
            {clients.data.rows.map((r) => (
              <li
                key={`${r.kind}-${r.id}`}
                className="flex flex-col gap-1 px-4 py-3 sm:flex-row sm:items-center sm:gap-4"
              >
                <div className="min-w-0 flex-1">
                  <Link
                    to={`/admin/clients/${r.kind}/${r.id}`}
                    className="font-medium hover:text-primary"
                  >
                    {r.name}
                  </Link>
                  <p className="truncate text-xs text-muted-foreground">
                    {r.kind === 'institute'
                      ? `Institute · ${r.seats_used ?? 0}${r.seats ? ` of ${r.seats}` : ''} students`
                      : `${r.email}${r.college ? ` · ${r.college}` : ''}`}
                    {r.last_active && ` · active ${formatDate(r.last_active)}`}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-2 text-sm">
                  <span>{r.plan}</span>
                  <Badge tone={STATUS_TONE[r.status as keyof typeof STATUS_TONE] ?? 'outline'}>
                    {r.status}
                    {r.trial_days_left !== null &&
                      r.status === 'trial' &&
                      ` · ${r.trial_days_left}d`}
                  </Badge>
                  <Usage row={r} />
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  )
}

function Analytics() {
  const data = useAdminAnalytics()
  if (data.isPending) return <Skeleton className="h-64" />
  if (data.isError)
    return (
      <p role="alert" className="text-sm text-destructive">
        {data.error.message}
      </p>
    )
  const a = data.data
  const byMeter = new Map<string, number>()
  for (const u of a.usage) byMeter.set(u.meter, (byMeter.get(u.meter) ?? 0) + u.count)
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <Stat label="Booked this month" value={rupees(a.revenue_month_paise)} />
        <Stat label="Paying" value={`${a.paying_institutes} inst · ${a.paying_students} stud`} />
        <Stat label="In trial" value={`${a.trial_institutes} inst · ${a.trial_students} stud`} />
        <Stat label="Active today / week" value={`${a.active_day} / ${a.active_week}`} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Last 30 days</CardTitle>
          </CardHeader>
          <CardContent className="pb-5 text-sm">
            <ul className="space-y-1">
              {[...byMeter.entries()].map(([meter, count]) => (
                <li key={meter} className="flex justify-between">
                  <span>{METER_LABEL[meter] ?? meter}</span>
                  <span className="tabular-nums">{count}</span>
                </li>
              ))}
              {byMeter.size === 0 && <li className="text-muted-foreground">Nothing yet</li>}
            </ul>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Trials by week</CardTitle>
          </CardHeader>
          <CardContent className="pb-5 text-sm">
            <ul className="space-y-1">
              {a.trials.map((w) => (
                <li key={w.week} className="flex justify-between">
                  <span>{formatDate(w.week)}</span>
                  <span className="tabular-nums">
                    {w.converted} of {w.started} paid
                  </span>
                </li>
              ))}
              {a.trials.length === 0 && <li className="text-muted-foreground">No trials yet</li>}
            </ul>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Open Search credits this month</CardTitle>
          </CardHeader>
          <CardContent className="pb-5 text-sm">
            {a.open_search.map((p) => (
              <p key={p.pool} className="flex justify-between">
                <span>{p.pool === 'students' ? 'Students' : 'Platform feed'}</span>
                <span className="tabular-nums">
                  {p.credits}
                  {p.limit !== null && ` / ${p.limit}`}
                </span>
              </p>
            ))}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Colleges with students on their own</CardTitle>
          </CardHeader>
          <CardContent className="pb-5 text-sm">
            <ul className="space-y-1">
              {a.leads.map((l) => (
                <li key={l.college} className="flex justify-between gap-2">
                  <span className="truncate">{l.college}</span>
                  <span className="shrink-0 tabular-nums">
                    {l.students} ({l.paying} paying)
                  </span>
                </li>
              ))}
              {a.leads.length === 0 && <li className="text-muted-foreground">None yet</li>}
            </ul>
          </CardContent>
        </Card>
      </div>
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Hit a limit</CardTitle>
        </CardHeader>
        <CardContent className="pb-5 text-sm">
          {a.at_limit.length === 0 ? (
            <p className="text-muted-foreground">Nobody this month</p>
          ) : (
            <ul className="space-y-1">
              {a.at_limit.map((r) => (
                <li key={r.id}>
                  <Link to={`/admin/clients/${r.kind}/${r.id}`} className="hover:text-primary">
                    {r.name}
                  </Link>
                  <span className="text-muted-foreground">
                    {' '}
                    · {r.plan} · {r.at_limit.join(', ')}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Cost and revenue this month</CardTitle>
        </CardHeader>
        <CardContent className="pb-5 text-sm">
          <ul className="space-y-1">
            {a.cost.map((c) => (
              <li key={String(c.id)} className="flex justify-between gap-2">
                <span className="truncate">{String(c.name)}</span>
                <span className="shrink-0 text-muted-foreground tabular-nums">
                  ${Number(c.cost_usd).toFixed(2)} · {String(c.youtube_units)} yt ·{' '}
                  {rupees(Number(c.revenue_paise))}
                </span>
              </li>
            ))}
            {a.cost.length === 0 && <li className="text-muted-foreground">None yet</li>}
          </ul>
        </CardContent>
      </Card>
    </div>
  )
}

function PlanCard({ plan, versions }: { plan: PlanRow; versions: PlanRow[] }) {
  const newVersion = useNewPlanVersion()
  const move = useMovePlan()
  const [editing, setEditing] = useState(false)
  const [limits, setLimits] = useState(JSON.stringify(plan.entitlements.limits ?? {}, null, 0))
  const [reason, setReason] = useState('')
  const newest = Math.max(...versions.map((v) => v.version))
  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-2">
        <div>
          <CardTitle className="text-base">
            {plan.name}{' '}
            <span className="text-sm font-normal text-muted-foreground">v{plan.version}</span>
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            {plan.audience}
            {plan.is_trial && ` · ${plan.trial_days}-day trial`} · {plan.clients} on it
            {plan.retired && ' · retired'}
          </p>
        </div>
        {plan.version === newest && (
          <Button size="sm" variant="ghost" onClick={() => setEditing(!editing)}>
            {editing ? 'Cancel' : 'New version'}
          </Button>
        )}
      </CardHeader>
      <CardContent className="space-y-2 pb-5 text-sm">
        {Object.keys(plan.prices).length > 0 && (
          <p>
            {Object.entries(plan.prices)
              .map(
                ([band, paise]) =>
                  `${rupees(paise)}${plan.audience === 'institute' ? ` (${band}+)` : ''}`,
              )
              .join(' · ')}
          </p>
        )}
        <p className="font-mono text-xs break-all text-muted-foreground">
          {JSON.stringify(plan.entitlements.limits)}
        </p>
        {editing && (
          <form
            className="space-y-2"
            onSubmit={(e) => {
              e.preventDefault()
              let parsed: Record<string, number | null>
              try {
                parsed = JSON.parse(limits) as Record<string, number | null>
              } catch {
                return
              }
              newVersion.mutate(
                { code: plan.code, limits: parsed, reason },
                { onSuccess: () => setEditing(false) },
              )
            }}
          >
            <Field id={`limits-${plan.id}`} label="Limits (JSON)">
              <Input
                id={`limits-${plan.id}`}
                value={limits}
                onChange={(e) => setLimits(e.target.value)}
              />
            </Field>
            <Field id={`reason-${plan.id}`} label="Why">
              <Input
                id={`reason-${plan.id}`}
                required
                minLength={3}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            </Field>
            <Button type="submit" size="sm" pending={newVersion.isPending}>
              Save as v{newest + 1}
            </Button>
            <PlanError error={newVersion.error} upgrade={false} />
          </form>
        )}
        {plan.version < newest && plan.clients > 0 && (
          <Button
            size="sm"
            variant="outline"
            pending={move.isPending}
            onClick={() =>
              move.mutate({
                planId: plan.id,
                to_version: newest,
                reason: 'Moved to the newest version',
              })
            }
          >
            Move {plan.clients} to v{newest}
          </Button>
        )}
      </CardContent>
    </Card>
  )
}

function Plans() {
  const plans = usePlans()
  if (plans.isPending) return <Skeleton className="h-64" />
  if (plans.isError)
    return (
      <p role="alert" className="text-sm text-destructive">
        {plans.error.message}
      </p>
    )
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {plans.data.map((p) => (
        <PlanCard key={p.id} plan={p} versions={plans.data.filter((v) => v.code === p.code)} />
      ))}
    </div>
  )
}

function Controls() {
  const controls = useControls()
  const set = useSetControl()
  const [reason, setReason] = useState('')
  if (!controls.data) return <Skeleton className="h-40" />
  return (
    <Card>
      <CardContent className="space-y-4 pt-5 pb-5">
        <Field id="control-reason" label="Why (needed to change a switch)">
          <Input id="control-reason" value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
        <ul className="divide-y text-sm">
          {controls.data.map((c) => (
            <li key={c.key} className="flex items-center justify-between gap-3 py-2">
              <span className="min-w-0">
                {CONTROL_LABEL[c.key] ?? c.key}
                {c.on && c.reason && <span className="text-muted-foreground"> · {c.reason}</span>}
              </span>
              <Button
                size="sm"
                variant={c.on ? 'destructive' : 'outline'}
                disabled={reason.trim().length < 3 || set.isPending}
                onClick={() => set.mutate({ key: c.key, on: !c.on, reason: reason.trim() })}
              >
                {c.on ? 'On' : 'Off'}
              </Button>
            </li>
          ))}
        </ul>
        <PlanError error={set.error} upgrade={false} />
      </CardContent>
    </Card>
  )
}

function History() {
  const history = useAdminHistory()
  if (!history.data) return <Skeleton className="h-40" />
  if (!history.data.length) return <EmptyState title="No changes yet" />
  return (
    <Card>
      <ul className="divide-y text-sm">
        {history.data.map((h, i) => (
          <li key={`${h.at}-${i}`} className="px-4 py-2">
            <span className="font-medium">{h.action}</span>
            <span className="text-muted-foreground">
              {' '}
              · {h.actor ?? 'system'} · {formatDateTime(h.at)}
              {h.reason && ` · ${h.reason}`}
            </span>
          </li>
        ))}
      </ul>
    </Card>
  )
}

/** The platform admin console (docs/adr/0018 §10). */
export function AdminPage() {
  const [params, setParams] = useSearchParams()
  const requested = params.get('tab') as Tab | null
  const tab: Tab = requested && TABS.includes(requested) ? requested : 'ops'
  return (
    <div className="space-y-6">
      <PageHeader title="Admin" />
      <Tabs<Tab>
        label="Admin"
        value={tab}
        onChange={(next) => setParams(next === 'ops' ? {} : { tab: next }, { replace: true })}
        tabs={[
          { value: 'ops', label: 'Today' },
          { value: 'clients', label: 'Clients' },
          { value: 'analytics', label: 'Numbers' },
          { value: 'plans', label: 'Plans' },
          { value: 'controls', label: 'Switches' },
          { value: 'history', label: 'History' },
        ]}
      />
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === 'ops' && <Ops />}
        {tab === 'clients' && <Clients />}
        {tab === 'analytics' && <Analytics />}
        {tab === 'plans' && <Plans />}
        {tab === 'controls' && <Controls />}
        {tab === 'history' && <History />}
      </div>
    </div>
  )
}
