import { useMemo, useState } from 'react'
import { Link } from 'react-router'

import { Card } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Input } from '@/components/ui/input'
import { PageHeader } from '@/components/ui/page-header'
import { Skeleton } from '@/components/ui/skeleton'
import { useMyJobs } from '@/features/me/api'
import { MatchSummary, ProfileCard, ResumesCard } from '@/features/me/parts'
import { OpeningBadges, OpeningDates } from '@/features/openings/parts'
import { useFromHere } from '@/lib/navigation'

/** A candidate's start page: their resume and the jobs the hiring team published. */
export function MyJobsPage() {
  const jobs = useMyJobs()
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
      <PageHeader
        title="Jobs for you"
        description="Shared by your placement / hiring team. Check how your resume matches, then prepare for the interview."
      />
      <div className="grid gap-4 lg:grid-cols-2 [&>*]:min-w-0">
        <ProfileCard />
        <ResumesCard />
      </div>
      {jobs.isPending && <Skeleton className="h-64" />}
      {jobs.isError && (
        <p role="alert" className="text-sm text-destructive">
          Couldn&apos;t load jobs: {jobs.error.message}
        </p>
      )}
      {jobs.data && jobs.data.jobs.length === 0 && (
        <EmptyState
          title="No jobs shared yet"
          description="When the hiring team publishes jobs, they appear here."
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
                      <OpeningBadges
                        family={j.role_family_label}
                        seniority={j.seniority_label}
                        mentionsMba={j.mentions_mba}
                        closed={j.closed}
                      />
                    </div>
                    <div className="shrink-0">
                      <MatchSummary match={j.match} />
                    </div>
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
