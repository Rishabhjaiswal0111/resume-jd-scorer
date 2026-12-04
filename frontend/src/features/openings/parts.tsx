import { ArrowRight, Check, Copy, ExternalLink, Info, Plus, RefreshCw } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'

import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { WorkInProgress } from '@/components/ui/progress'
import { formatAgo, formatClosing, formatDaysAgo, formatShortDate } from '@/lib/format'
import type { NavState } from '@/lib/navigation'

import {
  isSyncing,
  usePublish,
  useRenameBoard,
  useStartSync,
  type BoardInfo,
  type OpeningItem,
  type SyncStatus,
} from './api'
import { linkLabel } from './opening-fields'

/** Outside links: new tab, no referrer, no ranking credit (text from the internet). */
export const OUTSIDE = { target: '_blank', rel: 'noopener noreferrer nofollow' } as const

/**
 * The one action on an opening: Publish puts it on the candidates' list and in Jobs (its
 * JD read, prep gathered). Once published it shows that, with a link to the job;
 * archiving is done on the job page (team only).
 */
export function PublishButton(props: {
  openingId: string
  published: boolean
  jobId?: string | null
  linkState?: NavState
  size?: 'sm' | 'default'
}) {
  const publish = usePublish()
  if (props.published)
    return (
      <span className="inline-flex items-center gap-3 text-sm">
        <span className="inline-flex items-center gap-1 font-medium text-accent-foreground">
          <Check className="size-4" aria-hidden />
          Published
        </span>
        {props.jobId && (
          <Link
            to={`/jobs/${props.jobId}`}
            state={props.linkState}
            className={buttonVariants({ variant: 'outline', size: props.size ?? 'sm' })}
          >
            Open job
            <ArrowRight aria-hidden />
          </Link>
        )}
      </span>
    )
  return (
    <span className="inline-flex flex-col items-end gap-1">
      <Button
        size={props.size ?? 'sm'}
        pending={publish.isPending}
        pendingText="Publishing…"
        title="Candidates see it in their jobs, and it's added to your Jobs"
        onClick={() => publish.mutate({ openingId: props.openingId, publish: true })}
      >
        <Plus aria-hidden />
        Publish
      </Button>
      {publish.isError && (
        <span role="alert" className="max-w-48 text-right text-xs text-destructive">
          {publish.error.message}
        </span>
      )}
    </span>
  )
}

/**
 * "Posted today · Apply by 3 Dec (6 days left) · Full time": the same line wherever an
 * opening is shown. `extra` adds what's known (job type, department) and skips blanks.
 */
export function OpeningDates(props: {
  postedAt: string
  closesAt?: string | null
  extra?: (string | null | undefined)[]
  className?: string
}) {
  const closing = props.closesAt ? formatClosing(props.closesAt) : null
  const parts = [
    `Posted ${formatDaysAgo(props.postedAt)}`,
    props.closesAt &&
      (closing === 'closed'
        ? `Closed ${formatShortDate(props.closesAt)}`
        : closing === `closes ${formatShortDate(props.closesAt)}`
          ? `Apply by ${formatShortDate(props.closesAt)}` // not "(closes <same date>)"
          : `Apply by ${formatShortDate(props.closesAt)} (${closing})`),
    ...(props.extra ?? []),
  ].filter(Boolean)
  return <p className={props.className ?? 'text-sm text-muted-foreground'}>{parts.join(' · ')}</p>
}

export function OpeningBadges(props: {
  family: string
  seniority: string
  mentionsMba: boolean | null | undefined
  closed: boolean
  manual?: boolean
  /** Global search: found on a job board, not the company's careers site. */
  global?: boolean
}) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {props.closed && <Badge tone="danger">Closed</Badge>}
      {props.manual && <Badge tone="accent">Added by team</Badge>}
      {props.global && <Badge tone="outline">Global search</Badge>}
      <Badge>{props.family}</Badge>
      <Badge tone="outline">{props.seniority}</Badge>
      {props.mentionsMba && <Badge tone="accent">MBA / PGDM</Badge>}
    </div>
  )
}

export function OpeningRow(props: {
  item: OpeningItem
  linkState: NavState
  /** A list with both kinds (Published): badge the Global search ones. */
  showOrigin?: boolean
}) {
  const { item } = props
  return (
    <li className="flex flex-col gap-3 px-4 py-3 sm:flex-row sm:items-center sm:gap-4">
      <div className="min-w-0 flex-1 space-y-1.5">
        <Link
          to={`/openings/${item.id}`}
          state={props.linkState}
          className="block font-medium hover:text-primary"
        >
          {item.title}
        </Link>
        <p className="text-sm text-muted-foreground">
          <span className="font-medium text-foreground">{item.company}</span>
          {item.location && ` · ${item.location}`} · {formatDaysAgo(item.posted_at)}
          {item.publisher && ` · via ${item.publisher}`}
          {item.closes_at && !item.closed && ` · ${formatClosing(item.closes_at)}`}
        </p>
        <OpeningBadges
          family={item.role_family_label}
          seniority={item.seniority_label}
          mentionsMba={item.mentions_mba}
          closed={item.closed}
          manual={item.manual}
          global={props.showOrigin && item.origin === 'global'}
        />
      </div>
      <div className="flex shrink-0 items-center gap-2">
        <a
          href={item.url}
          {...OUTSIDE}
          className={buttonVariants({ variant: 'ghost', size: 'sm' })}
          aria-label={`${linkLabel(item)} for ${item.title} (opens in a new tab)`}
        >
          <ExternalLink aria-hidden />
          <span className="sm:hidden lg:inline">{linkLabel(item)}</span>
        </a>
        {!item.closed || item.published ? (
          <PublishButton
            openingId={item.id}
            published={item.published}
            jobId={item.job_id}
            linkState={props.linkState}
          />
        ) : null}
      </div>
    </li>
  )
}

/** "Last 7 days from 69 companies' careers sites · updated 2 h ago": shown on hover only. */
function syncSummary(sync: SyncStatus | null | undefined, companies: number, maxAgeDays: number) {
  if (!sync) return 'No openings gathered yet'
  const failed = sync.companies_failed > 0 ? ` · ${sync.companies_failed} sites didn’t answer` : ''
  return `Last ${maxAgeDays} days from ${companies} companies’ careers sites · updated ${formatAgo(sync.finished_at ?? sync.started_at)}${failed}`
}

/** Right of the tab row: "Sync latest data" for admins (details on hover), else just the details on hover. */
export function SyncButton(props: {
  sync: SyncStatus | null | undefined
  companies: number
  maxAgeDays: number
  /** An admin: may start a gathering (the API refuses others: it reads every company's site). */
  canStart: boolean
}) {
  const start = useStartSync()
  const { sync } = props
  const summary = syncSummary(sync, props.companies, props.maxAgeDays)
  const running = isSyncing(sync) || start.isPending
  const nextAllowed = sync?.next_allowed_at ? new Date(sync.next_allowed_at) : null
  const tooSoon = nextAllowed !== null && nextAllowed.getTime() > Date.now()
  if (!props.canStart)
    return (
      <span title={summary} aria-label={summary} role="img" className="p-1 text-muted-foreground">
        <Info className="size-4" aria-hidden />
      </span>
    )
  return (
    <>
      {start.isError && (
        <span role="alert" className="text-sm text-destructive">
          {start.error.message}
        </span>
      )}
      <Button
        variant="ghost"
        size="sm"
        disabled={running || tooSoon}
        title={
          tooSoon && nextAllowed
            ? `${summary}\nSynced moments ago; again from ${nextAllowed.toLocaleTimeString()}`
            : summary
        }
        onClick={() => start.mutate()}
        aria-label="Sync latest data"
      >
        <RefreshCw aria-hidden className={running ? 'animate-spin' : undefined} />
        {/* Icon only on phones: the tab row has three tabs beside it. */}
        <span className="hidden sm:inline">Sync latest data</span>
      </Button>
    </>
  )
}

/** Progress while the companies' sites are being read. */
export function SyncProgress(props: { sync: SyncStatus | null | undefined }) {
  const { sync } = props
  if (!isSyncing(sync)) return null
  const total = sync?.companies ?? 0
  return (
    <WorkInProgress
      title="Reading the companies’ careers sites…"
      value={total ? sync?.companies_done : undefined}
      max={total || undefined}
      count={total ? `${sync?.companies_done ?? 0} of ${total} companies` : undefined}
      detail="Takes a few minutes. The list fills in as each company is read; you can leave this page."
    />
  )
}

/** The candidates' page: its link to copy or open, and its heading. */
export function BoardPanel(props: { board: BoardInfo }) {
  const url = `${window.location.origin}/board/${props.board.token}`
  const [copied, setCopied] = useState(false)
  const [editing, setEditing] = useState(false)
  const [title, setTitle] = useState(props.board.title)
  const rename = useRenameBoard()

  async function copy() {
    try {
      await navigator.clipboard.writeText(url)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 2000)
    } catch {
      window.prompt('Copy this link', url)
    }
  }

  function save(event: FormEvent) {
    event.preventDefault()
    if (!title.trim()) return
    rename.mutate(title, { onSuccess: () => setEditing(false) })
  }

  return (
    <Card>
      <CardContent className="space-y-3 pt-4 sm:pt-6">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div className="min-w-0 space-y-0.5">
            <p className="text-sm font-medium">Candidate jobs page</p>
            <p className="text-sm text-muted-foreground">
              {props.board.count === 0
                ? 'Publish openings and candidates see them here, with a link to apply on the company’s careers page.'
                : 'Anyone with this link sees your published jobs.'}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Input
            readOnly
            value={url}
            aria-label="Link to the candidate jobs page"
            onFocus={(e) => e.currentTarget.select()}
            className="min-w-0 flex-1 font-mono text-xs sm:text-xs"
          />
          <Button variant="outline" onClick={() => void copy()}>
            {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
            {copied ? 'Copied' : 'Copy link'}
          </Button>
          <a href={url} {...OUTSIDE} className={buttonVariants({ variant: 'ghost' })}>
            <ExternalLink aria-hidden />
            Open
          </a>
        </div>
        {editing ? (
          <form onSubmit={save} className="flex flex-wrap items-center gap-2">
            <label htmlFor="board-title" className="text-sm text-muted-foreground">
              Heading
            </label>
            <Input
              id="board-title"
              value={title}
              maxLength={120}
              onChange={(e) => setTitle(e.target.value)}
              className="min-w-0 flex-1"
            />
            <Button
              type="submit"
              size="sm"
              disabled={!title.trim()}
              pending={rename.isPending}
              pendingText="Saving…"
            >
              Save
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </form>
        ) : (
          <p className="text-sm text-muted-foreground">
            Heading candidates see: <span className="text-foreground">{props.board.title}</span>{' '}
            <Button
              variant="link"
              size="sm"
              className="h-auto p-0"
              onClick={() => {
                setTitle(props.board.title)
                setEditing(true)
              }}
            >
              Change
            </Button>
          </p>
        )}
        {rename.isError && (
          <p role="alert" className="text-sm text-destructive">
            {rename.error.message}
          </p>
        )}
      </CardContent>
    </Card>
  )
}
