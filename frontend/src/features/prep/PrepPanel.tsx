import { RefreshCw } from 'lucide-react'
import { useCallback, useState, type FormEvent } from 'react'

import { Button } from '@/components/ui/button'
import { ProgressBar } from '@/components/ui/progress'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { formatDateTime } from '@/lib/format'

import {
  isPrepBusy,
  usePrepPack,
  useRefreshPrep,
  useUpdateCompany,
  type PrepItem,
  type PrepPack,
} from './api'
import { CandidateAccess, HideButton } from './CandidateAccess'
import { PrepPackView } from './PrepPackView'
import { ItemActionsContext } from './video-player'

type Job = {
  id: string
  title: string
  status: string
  company?: string | null
}

function CompanyForm({ job }: { job: Job }) {
  const [company, setCompany] = useState(job.company ?? '')
  const save = useUpdateCompany(job.id)
  const changed = company.trim() !== (job.company ?? '')

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    save.mutate({ company: company.trim() })
  }

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-3 sm:flex-row sm:items-end">
      <label className="flex-1 space-y-1 text-sm font-medium">
        <span>Company</span>
        <Input
          value={company}
          onChange={(e) => setCompany(e.target.value)}
          placeholder="e.g. Acme Corp"
          maxLength={120}
        />
      </label>
      <Button
        type="submit"
        variant="outline"
        disabled={!changed}
        pending={save.isPending}
        pendingText="Saving…"
      >
        Save
      </Button>
      {save.isError && (
        <p role="alert" className="text-sm text-destructive sm:self-center">
          {save.error.message}
        </p>
      )}
    </form>
  )
}

function Status({ pack, jobId }: { pack: PrepPack; jobId: string }) {
  const refresh = useRefreshPrep(jobId)
  const busy = isPrepBusy(pack)
  const waitUntil = pack.next_refresh_at
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
      <p className="flex items-center gap-2 text-muted-foreground" aria-live="polite">
        {busy ? (
          <span className="w-56 space-y-1.5">
            <span className="block">
              {pack.updating ? 'Looking for newer material…' : 'Gathering videos and news…'}
            </span>
            <ProgressBar label="Gathering prep material" />
          </span>
        ) : pack.status === 'failed' ? (
          <span className="text-destructive">
            Couldn&apos;t gather material: {pack.error_message}
          </span>
        ) : pack.fetched_at ? (
          `Gathered ${formatDateTime(pack.fetched_at)}`
        ) : (
          'Not gathered yet'
        )}
      </p>
      <Button
        size="sm"
        variant="outline"
        onClick={() => refresh.mutate()}
        disabled={busy || Boolean(waitUntil)}
        pending={refresh.isPending}
        pendingText="Starting…"
        title={
          waitUntil
            ? `Available after ${formatDateTime(waitUntil)}`
            : 'Search YouTube and the news again for the latest (uses YouTube credits). Otherwise the material is kept as it is.'
        }
      >
        <RefreshCw aria-hidden />
        Refresh
      </Button>
      {refresh.isError && (
        <p role="alert" className="w-full text-destructive">
          {refresh.error.message}
        </p>
      )}
    </div>
  )
}

/** Job page tab: what a candidate can use to prepare, and the controls that shape it. */
export function PrepPanel({ job }: { job: Job }) {
  const ready = job.status === 'ready'
  const pack = usePrepPack(job.id, ready)
  const setHidden = useUpdateCompany(job.id)
  const hideAction = useCallback(
    (item: PrepItem) => <HideButton jobId={job.id} url={item.url} />,
    [job.id],
  )
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Interview prep</CardTitle>
          <CardDescription>
            Videos and recent news a candidate can use to prepare for this role, found from its key
            skills and the company.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {/* key: reset the fields when the saved values change (e.g. prefilled by the parse) */}
          <CompanyForm key={job.company ?? ''} job={job} />
          {pack.data && <Status pack={pack.data} jobId={job.id} />}
          {/* Notes explain the content shown; hidden while it is being replaced. */}
          {pack.data && !isPrepBusy(pack.data) && pack.data.notes.length > 0 && (
            <ul className="space-y-1 text-sm text-muted-foreground">
              {pack.data.notes.map((note) => (
                <li key={note}>{note}</li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
      {!ready && (
        <p className="text-sm text-muted-foreground">
          Prep material is gathered once the job description has been read.
        </p>
      )}
      {pack.isPending && ready && <Skeleton className="h-64" />}
      {pack.isError && (
        <p role="alert" className="text-sm text-destructive">
          Couldn&apos;t load prep material: {pack.error.message}
        </p>
      )}
      {pack.data && pack.data.fetched_at && <CandidateAccess jobId={job.id} pack={pack.data} />}
      {pack.data && (pack.data.fetched_at || !isPrepBusy(pack.data)) && (
        <ItemActionsContext.Provider value={hideAction}>
          <PrepPackView
            pack={pack.data}
            roleTitle={job.title}
            onHideProfile={() => setHidden.mutate({ company_profile_hidden: true })}
            onShowProfile={() => setHidden.mutate({ company_profile_hidden: false })}
          />
        </ItemActionsContext.Provider>
      )}
      {pack.data && !pack.data.fetched_at && isPrepBusy(pack.data) && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Skeleton className="aspect-video" />
          <Skeleton className="aspect-video" />
          <Skeleton className="aspect-video" />
        </div>
      )}
    </div>
  )
}
