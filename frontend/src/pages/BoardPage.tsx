import { ChevronDown, ExternalLink } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useParams } from 'react-router'

import { Logo } from '@/components/brand/logo'
import { buttonVariants } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Input } from '@/components/ui/input'
import { ProgressBar } from '@/components/ui/progress'
import { Select } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { useBoard, useBoardOpening, type BoardOpening } from '@/features/openings/api'
import { closedText } from '@/features/openings/opening-fields'
import { OpeningBadges, OpeningDates, OUTSIDE } from '@/features/openings/parts'
import { isNotFound } from '@/lib/api/client'
import { cn } from '@/lib/utils'

function Details(props: { token: string; openingId: string }) {
  const detail = useBoardOpening(props.token, props.openingId)
  if (detail.isPending)
    return (
      <div className="space-y-2 text-sm text-muted-foreground">
        <p>Loading the description…</p>
        <ProgressBar label="Loading the description" className="max-w-xs" />
      </div>
    )
  if (detail.isError || !detail.data.description)
    return (
      <p className="text-sm text-muted-foreground">
        Read the full description on the company’s careers page.
      </p>
    )
  return (
    // Text from the company's careers site: plain text only, never HTML.
    <div className="max-w-prose text-sm leading-relaxed whitespace-pre-line">
      {detail.data.description}
    </div>
  )
}

function BoardRow(props: { token: string; opening: BoardOpening }) {
  const o = props.opening
  const [open, setOpen] = useState(false)
  const panelId = `details-${o.id}`
  return (
    <li className="space-y-3 px-4 py-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:gap-4">
        <div className="min-w-0 flex-1 space-y-1.5">
          <h2 className="font-medium">{o.title}</h2>
          <p className="text-sm text-muted-foreground">
            <span className="font-medium text-foreground">{o.company}</span>
            {o.location && ` · ${o.location}`}
          </p>
          <OpeningDates postedAt={o.posted_at} closesAt={o.closed ? null : o.closes_at} />
          <OpeningBadges
            family={o.role_family_label}
            seniority={o.seniority_label}
            mentionsMba={o.mentions_mba}
            closed={o.closed}
          />
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            aria-expanded={open}
            aria-controls={panelId}
            onClick={() => setOpen((v) => !v)}
            className={buttonVariants({ variant: 'ghost', size: 'sm' })}
          >
            Details
            <ChevronDown className={cn('transition-transform', open && 'rotate-180')} aria-hidden />
          </button>
          {o.closed ? (
            <span className="text-sm text-muted-foreground">
              {closedText(o.closed_reason, 'candidate')}
            </span>
          ) : (
            <a
              href={o.url}
              {...OUTSIDE}
              className={buttonVariants({ size: 'sm' })}
              aria-label={`Apply for ${o.title} at ${o.company} on their careers page (opens in a new tab)`}
            >
              Apply
              <ExternalLink aria-hidden />
            </a>
          )}
        </div>
      </div>
      {open && (
        <div id={panelId} className="rounded-lg bg-muted/50 p-4">
          <Details token={props.token} openingId={o.id} />
        </div>
      )}
    </li>
  )
}

/**
 * The candidates' jobs page: the openings the placement / hiring team published, opened
 * from the link they shared (no sign-in). Applying happens on each company's own careers
 * page; this page records nothing.
 */
export function BoardPage() {
  const { token = '' } = useParams()
  const board = useBoard(token)
  const [q, setQ] = useState('')
  const [family, setFamily] = useState('')

  const openings = board.data?.openings
  const families = useMemo(
    () => [...new Set((openings ?? []).map((o) => o.role_family_label))].sort(),
    [openings],
  )
  const shown = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean)
    return (openings ?? []).filter(
      (o) =>
        (!family || o.role_family_label === family) &&
        words.every((w) => `${o.title} ${o.company} ${o.location}`.toLowerCase().includes(w)),
    )
  }, [openings, q, family])

  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b bg-background">
        <div className="mx-auto flex h-14 max-w-4xl items-center px-4">
          <Logo />
        </div>
      </header>
      <main className="mx-auto w-full max-w-4xl flex-1 space-y-6 px-4 py-6 sm:py-8">
        {board.isPending && (
          <div className="space-y-4">
            <Skeleton className="h-10 w-2/3" />
            <Skeleton className="h-64" />
          </div>
        )}
        {board.isError && (
          <EmptyState
            title={isNotFound(board.error) ? 'This link doesn’t work any more' : 'Couldn’t load'}
            description={
              isNotFound(board.error)
                ? 'Ask whoever shared it for the current link.'
                : board.error.message
            }
          />
        )}
        {board.data && (
          <>
            <div className="space-y-1">
              <h1 className="text-2xl font-semibold sm:text-3xl">{board.data.title}</h1>
              <p className="text-muted-foreground">
                {board.data.openings.length === 0
                  ? 'Nothing here yet. Check back soon.'
                  : `${board.data.openings.length} openings. Apply on each company’s own careers page.`}
              </p>
            </div>
            {board.data.openings.length > 0 && (
              <>
                <div className="flex flex-wrap gap-2">
                  <Input
                    type="search"
                    value={q}
                    onChange={(e) => setQ(e.target.value)}
                    placeholder="Search title, company, city…"
                    aria-label="Search openings"
                    className="min-w-0 flex-1"
                  />
                  {families.length > 1 && (
                    <Select
                      aria-label="Role"
                      value={family}
                      onChange={(e) => setFamily(e.target.value)}
                      className="w-full sm:w-56"
                    >
                      <option value="">All roles</option>
                      {families.map((f) => (
                        <option key={f} value={f}>
                          {f}
                        </option>
                      ))}
                    </Select>
                  )}
                </div>
                {shown.length === 0 ? (
                  <EmptyState title="No openings match" description="Try other words." />
                ) : (
                  <Card>
                    <ul className="divide-y">
                      {shown.map((o) => (
                        <BoardRow key={o.id} token={token} opening={o} />
                      ))}
                    </ul>
                  </Card>
                )}
              </>
            )}
          </>
        )}
      </main>
    </div>
  )
}
