import { useState, type FormEvent } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Field } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { PageHeader } from '@/components/ui/page-header'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Stat } from '@/components/ui/stat'
import { useMe } from '@/features/auth/api'
import { useAddStaff, useInstitute, useNewCode } from '@/features/institute/api'
import { MeterBar, PlanError } from '@/features/plans/parts'
import { formatDate } from '@/lib/format'

function AddStaff() {
  const add = useAddStaff()
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState('recruiter')
  function submit(event: FormEvent) {
    event.preventDefault()
    add.mutate(
      { email: email.trim(), name: name.trim(), password, role },
      {
        onSuccess: () => {
          setEmail('')
          setName('')
          setPassword('')
        },
      },
    )
  }
  return (
    <form onSubmit={submit} className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      <Field id="staff-name" label="Name">
        <Input id="staff-name" required value={name} onChange={(e) => setName(e.target.value)} />
      </Field>
      <Field id="staff-email" label="Email">
        <Input
          id="staff-email"
          type="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
      </Field>
      <Field id="staff-password" label="Password" hint="At least 8 characters. Share it with them.">
        <Input
          id="staff-password"
          type="password"
          minLength={8}
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
      </Field>
      <Field id="staff-role" label="Role">
        <Select
          className="w-full"
          id="staff-role"
          value={role}
          onChange={(e) => setRole(e.target.value)}
        >
          <option value="recruiter">Team member</option>
          <option value="org_admin">Admin</option>
        </Select>
      </Field>
      <div className="space-y-2 sm:col-span-2">
        <Button type="submit" size="sm" pending={add.isPending} pendingText="Adding…">
          Add
        </Button>
        <PlanError error={add.error} upgrade={false} />
      </div>
    </form>
  )
}

/** The institute's settings: plan and usage (with the per-student cap our team sets),
 * students, team, invite code. */
export function InstitutePage() {
  const me = useMe()
  const institute = useInstitute()
  const newCode = useNewCode()
  const [adding, setAdding] = useState(false)
  const admin = me.data?.role === 'org_admin' || me.data?.role === 'admin'

  if (institute.isPending) return <Skeleton className="h-64" />
  if (institute.isError)
    return (
      <p role="alert" className="text-sm text-destructive">
        {institute.error.message}
      </p>
    )
  const o = institute.data
  return (
    <div className="space-y-6">
      <PageHeader title={o.name} />
      {o.warning && (
        <p
          role="status"
          className="rounded-lg bg-score-medium/15 px-3 py-2 text-sm text-score-medium"
        >
          {o.warning}
        </p>
      )}
      <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <Stat
          label="Plan"
          value={`${o.plan.plan}${o.plan.status !== 'active' && o.plan.status !== 'trial' ? ` · ${o.plan.status}` : ''}`}
        />
        <Stat label="Students" value={`${o.seats_used}${o.seats ? ` of ${o.seats}` : ''}`} />
        <Stat
          label="Team"
          value={`${o.staff_used}${o.staff_limit ? ` of ${o.staff_limit}` : ''}`}
        />
        <Stat
          label={o.plan.status === 'trial' ? 'Trial ends' : 'Resets'}
          value={
            o.plan.status === 'trial' && o.plan.trial_ends_at
              ? formatDate(o.plan.trial_ends_at)
              : o.plan.period_end
                ? formatDate(o.plan.period_end)
                : '—'
          }
        />
      </dl>
      <Card>
        <CardContent className="space-y-4 pt-5 pb-5">
          {o.plan.meters.map((m) => (
            <MeterBar key={m.meter} meter={m} />
          ))}
          {o.per_student_cap && (
            <p className="text-sm text-muted-foreground">
              Each student: up to {o.per_student_cap} checks a month
            </p>
          )}
        </CardContent>
      </Card>
      {admin && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Student sign-up</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 pb-5">
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <span>Code</span>
              <span className="font-mono text-base font-semibold">{o.invite_code}</span>
              <Button
                size="sm"
                variant="ghost"
                pending={newCode.isPending}
                onClick={() => newCode.mutate()}
              >
                New code
              </Button>
            </div>
            <PlanError error={newCode.error} upgrade={false} />
          </CardContent>
        </Card>
      )}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle className="text-base">Team</CardTitle>
          {admin && (
            <Button size="sm" variant="ghost" onClick={() => setAdding(!adding)}>
              {adding ? 'Done' : 'Add'}
            </Button>
          )}
        </CardHeader>
        <CardContent className="space-y-4 pb-5">
          {adding && <AddStaff />}
          <ul className="divide-y text-sm">
            {o.staff.map((s) => (
              <li key={s.id} className="flex items-center justify-between gap-2 py-2">
                <span className="min-w-0 truncate">
                  {s.name} <span className="text-muted-foreground">· {s.email}</span>
                </span>
                {s.role !== 'recruiter' && <Badge tone="outline">Admin</Badge>}
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Students this month</CardTitle>
        </CardHeader>
        <CardContent className="pb-5">
          {o.students.length === 0 ? (
            <p className="text-sm text-muted-foreground">No students yet.</p>
          ) : (
            <ul className="divide-y text-sm">
              {o.students.map((s) => (
                <li key={s.id} className="flex items-center justify-between gap-2 py-2">
                  <span className="min-w-0 truncate">
                    {s.name}
                    {s.program && <span className="text-muted-foreground"> · {s.program}</span>}
                  </span>
                  <span className="shrink-0 tabular-nums">{s.checks}</span>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
