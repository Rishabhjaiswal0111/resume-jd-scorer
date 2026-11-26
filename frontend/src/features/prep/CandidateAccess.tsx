import { CheckCircle2, EyeOff, Flag, ShieldCheck, Undo2 } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { SegmentedControl } from '@/components/ui/segmented-control'
import { formatDateTime } from '@/lib/format'

import {
  useApprovePrep,
  useHideItem,
  useUnhideItem,
  useUpdateCompany,
  type ItemReport,
  type PrepPack,
} from './api'
import { EXTERNAL } from './items'

const REASON: Record<ItemReport['reasons'][number], string> = {
  not_relevant: 'not relevant',
  inappropriate: 'inappropriate',
  misleading: 'misleading',
  broken: "doesn't work",
  other: 'other',
}

function SubHeading({ children }: { children: string }) {
  return (
    <h3 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
      {children}
    </h3>
  )
}

function Status({ pack }: { pack: PrepPack }) {
  const r = pack.review
  const at = r.approved_at ? formatDateTime(r.approved_at) : ''
  const text = {
    latest: 'Candidates see the newest material as soon as it is gathered.',
    nothing:
      'Candidates see nothing yet. Check the material below, hide anything unsuitable, then approve it.',
    approved: `Candidates see the material below (approved ${at}).`,
    approved_older: `Candidates still see the version you approved ${at}. Approve to show them this newer material.`,
  }[r.candidates_see]
  const ok = r.candidates_see === 'approved' || r.candidates_see === 'latest'
  return (
    <p className="flex items-start gap-2 text-sm">
      {ok ? (
        <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-score-strong" aria-hidden />
      ) : (
        <ShieldCheck className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
      )}
      <span>{text}</span>
    </p>
  )
}

/** Job page, Interview prep tab: what candidates may see, and their reports. */
export function CandidateAccess({ jobId, pack }: { jobId: string; pack: PrepPack }) {
  const approve = useApprovePrep(jobId)
  const hide = useHideItem(jobId)
  const unhide = useUnhideItem(jobId)
  const setReview = useUpdateCompany(jobId)
  const r = pack.review
  const canApprove = r.required && r.candidates_see !== 'approved' && Boolean(pack.fetched_at)
  const error = approve.error ?? hide.error ?? unhide.error ?? setReview.error
  const open = pack.reports.filter((x) => !x.hidden)

  return (
    <Card>
      <CardHeader>
        <CardTitle>What candidates see</CardTitle>
        <CardDescription>
          Videos and news are filtered automatically (age-restricted, adult or misleading content,
          off-topic results). You have the final say: hide anything unsuitable.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="flex flex-wrap items-center gap-3">
          <SegmentedControl<'review' | 'open'>
            label="When candidates see new material"
            value={r.required ? 'review' : 'open'}
            onChange={(v) => setReview.mutate({ prep_review_required: v === 'review' })}
            options={[
              { value: 'review', label: 'After I approve it' },
              { value: 'open', label: 'Straight away' },
            ]}
          />
          {canApprove && (
            <Button
              size="sm"
              onClick={() => approve.mutate()}
              pending={approve.isPending}
              pendingText="Approving…"
            >
              <CheckCircle2 aria-hidden />
              Approve for candidates
            </Button>
          )}
        </div>
        <Status pack={pack} />

        {pack.reports.length > 0 && (
          <section className="space-y-2">
            <SubHeading>Reported by candidates</SubHeading>
            <ul className="divide-y rounded-lg border">
              {pack.reports.map((x) => (
                <li key={x.url} className="flex items-start gap-3 px-3 py-2.5 text-sm">
                  <Flag className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />
                  <span className="min-w-0 flex-1">
                    <a href={x.url} {...EXTERNAL} className="font-medium hover:underline">
                      {x.title}
                    </a>
                    <span className="block text-xs text-muted-foreground">
                      {x.count} {x.count === 1 ? 'candidate' : 'candidates'}:{' '}
                      {x.reasons.map((reason) => REASON[reason]).join(', ')} ·{' '}
                      {formatDateTime(x.last_at)}
                    </span>
                  </span>
                  {x.hidden ? (
                    <Badge tone="outline">Hidden</Badge>
                  ) : (
                    <Button
                      size="sm"
                      variant="outline"
                      pending={hide.isPending && hide.variables === x.url}
                      disabled={hide.isPending}
                      onClick={() => hide.mutate(x.url)}
                    >
                      <EyeOff aria-hidden />
                      Hide
                    </Button>
                  )}
                </li>
              ))}
            </ul>
            {open.length > 0 && (
              <p className="text-xs text-muted-foreground">
                Hiding removes it for every candidate on this job, also after a refresh.
              </p>
            )}
          </section>
        )}

        {pack.hidden.length > 0 && (
          <details className="text-sm">
            <summary className="cursor-pointer text-muted-foreground">
              Hidden from candidates ({pack.hidden.length})
            </summary>
            <ul className="mt-2 space-y-2">
              {pack.hidden.map((item) => (
                <li key={item.url} className="flex items-start gap-3">
                  <span className="min-w-0 flex-1">
                    <a href={item.url} {...EXTERNAL} className="hover:underline">
                      {item.title}
                    </a>
                    <span className="block text-xs text-muted-foreground">
                      {item.kind === 'video' ? 'Video' : 'Article'}
                      {item.source_name ? ` · ${item.source_name}` : ''}
                    </span>
                  </span>
                  <Button
                    size="sm"
                    variant="ghost"
                    pending={unhide.isPending && unhide.variables === item.url}
                    disabled={unhide.isPending}
                    onClick={() => unhide.mutate(item.url)}
                  >
                    <Undo2 aria-hidden />
                    Show again
                  </Button>
                </li>
              ))}
            </ul>
          </details>
        )}
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error.message}
          </p>
        )}
      </CardContent>
    </Card>
  )
}

/** The recruiter's "Hide" next to each video / article. */
export function HideButton({ jobId, url }: { jobId: string; url: string }) {
  const hide = useHideItem(jobId)
  return (
    <Button
      size="sm"
      variant="ghost"
      className="h-7 shrink-0 px-2 text-xs text-muted-foreground"
      pending={hide.isPending}
      onClick={() => hide.mutate(url)}
      title="Hide from every candidate on this job"
    >
      <EyeOff aria-hidden />
      Hide
    </Button>
  )
}
