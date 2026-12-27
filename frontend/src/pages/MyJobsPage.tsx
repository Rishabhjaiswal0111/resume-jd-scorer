import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import { Badge } from '@/components/ui/badge'
import { Card } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Input } from '@/components/ui/input'
import { PageHeader } from '@/components/ui/page-header'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs } from '@/components/ui/tabs'
import { useMe } from '@/features/auth/api'
import { meterOf, useMyPlan, type MyPlan } from '@/features/plans/api'
import { MeterLine, PlanError } from '@/features/plans/parts'
import { FindJobs, GapsCard, TrackedList } from '@/features/student/parts'
import { useMyJobs } from '@/features/me/api'
import { AccountBar, MatchSummary } from '@/features/me/parts'
import { OpeningDates } from '@/features/openings/parts'
import { useFromHere } from '@/lib/navigation'

type Tab = 'mine' | 'find'

/** A student on their own plan: the jobs they added, and finding more (docs/adr/0018). */
function OwnJobs() {
  const plan = useMyPlan()
  const [params, setParams] = useSearchParams()
  const tab: Tab = params.get('tab') === 'find' ? 'find' : 'mine'
  const [problem, setProblem] = useState<unknown>(null)
  return (
    <div className="space-y-6">
      <PageHeader title="Your jobs" />
      <AccountBar />
      <MeterLine plan={plan.data} meter="job_added" />
      <PlanError error={problem} />
      <Tabs<Tab>
        label="Jobs"
        value={tab}
        onChange={(next) => {
          setProblem(null)
          setParams(next === 'find' ? { tab: 'find' } : {}, { replace: true })
        }}
        tabs={[
          { value: 'mine', label: 'My jobs' },
          { value: 'find', label: 'Find jobs' },
        ]}
      />
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="space-y-6">
        {tab === 'mine' ? (
          <>
            <GapsCard />
            <TrackedList />
          </>
        ) : (
          <FindJobs onError={setProblem} jobsLeft={meterOf(plan.data, 'job_added')?.left ?? null} />
        )}
      </div>
    </div>
  )
}

/** A candidate's start page: their own jobs (on their own plan), or the jobs their
 * institute published. */
export function MyJobsPage() {
  const me = useMe()
  if (me.data && !me.data.organization) return <OwnJobs />
  return <PublishedJobs />
}

function PublishedJobs() {
  const jobs = useMyJobs()
  const plan = useMyPlan()
  const [q, setQ] = useState('')
  const linkState = useFromHere('Jobs')
  const shown = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean)
    return (jobs.data?.jobs ?? []).filter((j) =>
      words.every((w) => `${j.title} ${j.company} ${j.location}`.toLowerCase().includes(w)),
    )
  }, [jobs.data, q])

  return (
    <div className="space-y-6">
      <PageHeader title="Jobs for you" />
      <AccountBar />
      <InstituteChecks plan={plan.data} />
      <GapsCard />
      {jobs.isPending && <Skeleton className="h-64" />}
      {jobs.isError && (
        <p role="alert" className="text-sm text-destructive">
          Couldn&apos;t load jobs: {jobs.error.message}
        </p>
      )}
      {jobs.data && jobs.data.jobs.length === 0 && (
        <EmptyState
          title="No jobs shared yet"
          description="Jobs appear here when the hiring team shares them."
        />
      )}
      {jobs.data && jobs.data.jobs.length > 0 && (
        <>
          <Input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search title, company, city…"
            aria-label="Search jobs"
          />
          {shown.length === 0 ? (
            <EmptyState title="No jobs match" description="Try other words." />
          ) : (
            <Card>
              <ul className="divide-y">
                {shown.map((j) => (
                  <li
                    key={j.id}
                    className="flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-center sm:gap-4"
                  >
                    <div className="min-w-0 flex-1 space-y-1.5">
                      <Link
                        to={`/my/jobs/${j.id}`}
                        state={linkState}
                        className="block font-medium hover:text-primary"
                      >
                        {j.title}
                      </Link>
                      <p className="text-sm text-muted-foreground">
                        <span className="font-medium text-foreground">{j.company}</span>
                        {j.location && ` · ${j.location}`}
                      </p>
                      <OpeningDates
                        postedAt={j.posted_at}
                        closesAt={j.closed ? null : j.closes_at}
                      />
                      {j.closed && <Badge tone="danger">Closed</Badge>}
                    </div>
                    <Link to={`/my/jobs/${j.id}`} state={linkState} className="shrink-0">
                      <MatchSummary match={j.match} />
                    </Link>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </>
      )}
    </div>
  )
}

/** An institute student's checks this month (their own, and the cap if one is set). */
function InstituteChecks({ plan }: { plan: MyPlan | undefined }) {
  const m = meterOf(plan, 'match_check')
  if (!m || m.mine === null || m.mine === undefined) return null
  return (
    <p className="text-xs text-muted-foreground">
      {m.mine} check{m.mine === 1 ? '' : 's'} this month
      {m.my_cap ? ` of ${m.my_cap}` : ''}
      {m.left === 0 && " · your institute's checks are used"}
    </p>
  )
}
