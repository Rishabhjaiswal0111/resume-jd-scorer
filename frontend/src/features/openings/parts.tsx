import { Check, Copy, ExternalLink, Plus, RefreshCw } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'

import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { WorkInProgress } from '@/components/ui/progress'
import { formatAgo, formatClosing, formatDaysAgo, formatShortDate } from '@/lib/format'
import type { NavState } from '@/lib/navigation'
import { cn } from '@/lib/utils'

import {
  isSyncing,
  usePublish,
  useRenameBoard,
  useStartSync,
  type BoardInfo,
  type OpeningItem,
  type SyncStatus,
} from './api'

/** Outside links: new tab, no referrer, no ranking credit (text from the internet). */
export const OUTSIDE = { target: '_blank', rel: 'noopener noreferrer nofollow' } as const

export function PublishButton(props: {
  openingId: string
  published: boolean
  size?: 'sm' | 'default'
  className?: string
}) {
  const publish = usePublish()
  // The screen shows the new state at once (optimistic); the words follow the request.
  const publishing = publish.variables?.publish ?? !props.published
  return (
    <span className="inline-flex flex-col items-end gap-1">
      <Button
        size={props.size ?? 'sm'}
        variant={props.published ? 'secondary' : 'outline'}
        aria-pressed={props.published}
        title={props.published ? 'Candidates see this. Click to unpublish.' : undefined}
        pending={publish.isPending}
        pendingText={publishing ? 'Publishing…' : 'Unpublishing…'}
        className={cn(props.published && 'bg-accent text-accent-foreground', props.className)}
        onClick={() => publish.mutate({ openingId: props.openingId, publish: !props.published })}
      >
        {props.published ? <Check aria-hidden /> : <Plus aria-hidden />}
        {props.published ? 'Published' : 'Publish'}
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
}) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {props.closed && <Badge tone="danger">Closed</Badge>}
      {props.manual && <Badge tone="accent">Added by team</Badge>}
      <Badge>{props.family}</Badge>
      <Badge tone="outline">{props.seniority}</Badge>
      {props.mentionsMba && <Badge tone="accent">MBA / PGDM</Badge>}
    </div>
  )
}

export function OpeningRow(props: { item: OpeningItem; linkState: NavState }) {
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
          {item.closes_at && !item.closed && ` · ${formatClosing(item.closes_at)}`}
        </p>
        <OpeningBadges
          family={item.role_family_label}
          seniority={item.seniority_label}
          mentionsMba={item.mentions_mba}
          closed={item.closed}
          manual={item.manual}
        />
      </div>
      <div className="flex shrink-0 items-center gap-2">
        {item.job_id && (
          <Link
            to={`/jobs/${item.job_id}`}
            state={props.linkState}
            className="text-xs font-medium text-primary"
          >
            In Jobs
          </Link>
        )}
        <a
          href={item.url}
          {...OUTSIDE}
          className={buttonVariants({ variant: 'ghost', size: 'sm' })}
          aria-label={`Careers page for ${item.title} (opens in a new tab)`}
        >
          <ExternalLink aria-hidden />
          <span className="sm:hidden lg:inline">{item.manual ? 'Apply page' : 'Careers page'}</span>
        </a>
        <PublishButton openingId={item.id} published={item.published} />
      </div>
    </li>
  )
}

/** "Updated 2 h ago from 69 companies · Refresh", or what is happening right now. */
export function SyncLine(props: {
  sync: SyncStatus | null | undefined
  companies: number
  maxAgeDays: number
  /** An admin: may start a gathering ("Refresh"). */
  canStart: boolean
}) {
  const start = useStartSync()
  // Gathering reads every company's site: admins only (the API refuses others).
  const canStart = props.canStart
  const { sync } = props
  const running = isSyncing(sync) || start.isPending
  const nextAllowed = sync?.next_allowed_at ? new Date(sync.next_allowed_at) : null
  const tooSoon = nextAllowed !== null && nextAllowed.getTime() > Date.now()
  const total = sync && isSyncing(sync) ? sync.companies : 0
  if (running)
    return (
      <WorkInProgress
        title="Reading the companies’ careers sites…"
        value={total ? sync?.companies_done : undefined}
        max={total || undefined}
        count={total ? `${sync?.companies_done ?? 0} of ${total} companies` : undefined}
        detail="Takes a few minutes. The list fills in as each company is read; you can leave this page."
      />
    )
  return (
    <div
      className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground"
      aria-live="polite"
    >
      {sync ? (
        <span>
          Last {props.maxAgeDays} days from {props.companies} companies’ careers sites · updated{' '}
          {formatAgo(sync.finished_at ?? sync.started_at)}
          {sync.companies_failed > 0 && ` · ${sync.companies_failed} sites didn’t answer`}
        </span>
      ) : (
        <span>No openings gathered yet.</span>
      )}
      {canStart && (
        <Button
          variant="ghost"
          size="sm"
          disabled={tooSoon}
          title={
            tooSoon && nextAllowed
              ? `Gathered moments ago; again from ${nextAllowed.toLocaleTimeString()}`
              : undefined
          }
          onClick={() => start.mutate()}
        >
          <RefreshCw aria-hidden />
          Refresh
        </Button>
      )}
      {start.isError && (
        <span role="alert" className="text-destructive">
          {start.error.message}
        </span>
      )}
    </div>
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
                : `${props.board.count} published · anyone with this link sees them and applies on the company’s careers page.`}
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
