import { Plus } from 'lucide-react'
import { Link, useLocation, useSearchParams } from 'react-router'

import { buttonVariants } from '@/components/ui/button'
import { EmptyState } from '@/components/ui/empty-state'
import { PageHeader } from '@/components/ui/page-header'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs } from '@/components/ui/tabs'
import { useJobs } from '@/features/jobs/api'
import { JobCard } from '@/features/jobs/JobCard'
import { useFromHere } from '@/lib/navigation'

type View = 'published' | 'archived'

/**
 * Jobs are the published openings (what candidates see), so the two lists always agree.
 * Archived ones are kept, with their candidates and scores, under Archived.
 */
export function JobsPage() {
  const [params, setParams] = useSearchParams()
  const location = useLocation()
  const view: View = params.get('view') === 'archived' ? 'archived' : 'published'
  const published = useJobs()
  const archived = useJobs(true)
  const jobs = view === 'archived' ? archived : published
  const fromHere = useFromHere('All jobs')
  return (
    <div className="space-y-6">
      <PageHeader
        title="Jobs"
        actions={
          <Link to="/openings/new" className={buttonVariants()}>
            <Plus aria-hidden />
            Add opening
          </Link>
        }
      />
      <Tabs
        label="Jobs"
        value={view}
        onChange={(next) =>
          setParams(next === 'archived' ? { view: next } : {}, {
            replace: true,
            state: location.state,
          })
        }
        tabs={[
          { value: 'published', label: 'Published', count: published.data?.length },
          { value: 'archived', label: 'Archived', count: archived.data?.length },
        ]}
      />
      <div role="tabpanel" id={`panel-${view}`} aria-labelledby={`tab-${view}`}>
        {jobs.isPending && (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            <Skeleton className="h-36" />
            <Skeleton className="h-36" />
            <Skeleton className="h-36" />
          </div>
        )}
        {jobs.isError && (
          <p role="alert" className="text-sm text-destructive">
            Couldn&apos;t load your jobs: {jobs.error.message}
          </p>
        )}
        {jobs.isSuccess &&
          (jobs.data.length === 0 ? (
            view === 'archived' ? (
              <EmptyState title="Nothing archived" />
            ) : (
              <EmptyState
                title="Nothing published yet"
                description="Publish an opening: candidates see it, and it shows here."
                action={
                  <Link to="/openings" className={buttonVariants()}>
                    Go to openings
                  </Link>
                }
              />
            )
          ) : (
            <ul className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
              {jobs.data.map((job) => (
                <li key={job.id}>
                  <JobCard job={job} linkState={fromHere} />
                </li>
              ))}
            </ul>
          ))}
      </div>
    </div>
  )
}
