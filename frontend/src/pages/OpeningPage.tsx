import { Briefcase, ExternalLink, Pencil, RotateCcw, XCircle } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'

import { BackLink } from '@/components/ui/back-link'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Skeleton } from '@/components/ui/skeleton'
import {
  useAddAsJob,
  useCloseOpening,
  useEditOpening,
  useOpening,
  useReopenOpening,
  type OpeningDetail,
} from '@/features/openings/api'
import { useCompanies } from '@/features/openings/companies-api'
import { closedText, openingFields } from '@/features/openings/opening-fields'
import { OpeningForm } from '@/features/openings/OpeningForm'
import { OpeningBadges, OpeningDates, OUTSIDE, PublishButton } from '@/features/openings/parts'
import { isNotFound } from '@/lib/api/client'
import { useFromHere } from '@/lib/navigation'

function Shell(props: { children: React.ReactNode }) {
  return (
    <div className="space-y-6">
      <BackLink fallback={{ to: '/openings', label: 'Openings' }} />
      {props.children}
    </div>
  )
}

function EditCard(props: { opening: OpeningDetail; onDone: () => void }) {
  const edit = useEditOpening(props.opening.id)
  const companies = useCompanies()
  return (
    <Card>
      <CardHeader>
        <CardTitle>Edit opening</CardTitle>
      </CardHeader>
      <CardContent>
        <OpeningForm
          initial={openingFields(props.opening)}
          sectors={companies.data?.sectors ?? []}
          submitLabel="Save changes"
          saving={edit.isPending}
          error={edit.isError ? edit.error.message : null}
          onSubmit={(fields) => edit.mutate(fields, { onSuccess: props.onDone })}
          onCancel={props.onDone}
        />
      </CardContent>
    </Card>
  )
}

export function OpeningPage() {
  const { openingId = '' } = useParams()
  const opening = useOpening(openingId)
  const addAsJob = useAddAsJob()
  const close = useCloseOpening(openingId)
  const reopen = useReopenOpening(openingId)
  const navigate = useNavigate()
  const fromHere = useFromHere(opening.data?.title ?? 'Opening')
  const [editing, setEditing] = useState(false)

  if (opening.isPending)
    return (
      <Shell>
        <Skeleton className="h-10 w-2/3" />
        <Skeleton className="h-96" />
      </Shell>
    )
  if (opening.isError)
    return (
      <Shell>
        <EmptyState
          title={isNotFound(opening.error) ? 'Opening not found' : 'Couldn’t load this opening'}
          description={isNotFound(opening.error) ? undefined : opening.error.message}
        />
      </Shell>
    )

  const o = opening.data
  const error = addAsJob.error ?? close.error ?? reopen.error
  return (
    <Shell>
      <div className="space-y-3">
        <h1 className="text-2xl font-semibold sm:text-3xl">{o.title}</h1>
        <p className="text-muted-foreground">
          <span className="font-medium text-foreground">{o.company}</span>
          {o.location && ` · ${o.location}`}
        </p>
        <OpeningDates
          postedAt={o.posted_at}
          closesAt={o.closes_at}
          extra={[o.employment_type, o.department, o.sector]}
        />
        <OpeningBadges
          family={o.role_family_label}
          seniority={o.seniority_label}
          mentionsMba={o.mentions_mba}
          closed={o.closed}
          manual={o.manual}
        />
      </div>

      {o.closed && (
        <div
          role="status"
          className="rounded-lg bg-destructive/10 px-4 py-3 text-sm text-destructive"
        >
          <span className="font-medium">Closed:</span> {closedText(o.closed_reason, 'team')}.{' '}
          {o.published
            ? 'Candidates see it as no longer open on your jobs page.'
            : 'It can’t be published.'}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2">
        {!o.closed && <PublishButton openingId={o.id} published={o.published} size="default" />}
        <a href={o.url} {...OUTSIDE} className={buttonVariants({ variant: 'outline' })}>
          <ExternalLink aria-hidden />
          {o.manual ? 'Application page' : 'Careers page'}
        </a>
        {o.job_id ? (
          <Link
            to={`/jobs/${o.job_id}`}
            state={fromHere}
            className={buttonVariants({ variant: 'ghost' })}
          >
            <Briefcase aria-hidden />
            Open in Jobs
          </Link>
        ) : (
          <Button
            variant="ghost"
            pending={addAsJob.isPending}
            pendingText="Adding…"
            title="Score candidates in your database against this opening"
            onClick={() =>
              addAsJob.mutate(o.id, {
                onSuccess: (r) => navigate(`/jobs/${r.job_id}`, { state: fromHere }),
              })
            }
          >
            <Briefcase aria-hidden />
            Add to Jobs
          </Button>
        )}
        {o.can_edit && !editing && (
          <>
            <Button variant="ghost" onClick={() => setEditing(true)}>
              <Pencil aria-hidden />
              Edit
            </Button>
            {o.closed ? (
              o.closed_reason === 'closed_by_team' && (
                <Button
                  variant="ghost"
                  pending={reopen.isPending}
                  pendingText="Reopening…"
                  onClick={() => reopen.mutate()}
                >
                  <RotateCcw aria-hidden />
                  Reopen
                </Button>
              )
            ) : (
              <Button
                variant="ghost"
                pending={close.isPending}
                pendingText="Closing…"
                onClick={() => {
                  if (
                    window.confirm(
                      `Close “${o.title}”? It leaves the Openings list and candidates see it as closed.`,
                    )
                  )
                    close.mutate()
                }}
              >
                <XCircle aria-hidden />
                Close opening
              </Button>
            )}
          </>
        )}
      </div>
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error.message}
        </p>
      )}

      {editing && <EditCard opening={o} onDone={() => setEditing(false)} />}

      <Card>
        <CardHeader>
          <CardTitle>Job description</CardTitle>
        </CardHeader>
        <CardContent>
          {o.description ? (
            // Text from a careers site or typed by the team: plain text only, never HTML.
            <div className="max-w-prose text-sm leading-relaxed whitespace-pre-line">
              {o.description}
            </div>
          ) : (
            <p
              className="text-sm text-muted-foreground"
              role={o.description_error ? 'alert' : undefined}
            >
              {o.description_error
                ? 'The careers site didn’t answer just now. Read it there, or reload this page later.'
                : 'No description on the careers site’s list. Read it there.'}
            </p>
          )}
          <p className="mt-4 text-xs text-muted-foreground">
            {o.manual ? (
              <>Added by {o.added_by ?? 'the team'}. Candidates apply through the link above.</>
            ) : (
              <>
                From{' '}
                <a href={o.url} {...OUTSIDE} className="underline underline-offset-2">
                  {new URL(o.url).hostname}
                </a>
                . The company’s page is the one to trust: details can change there.
              </>
            )}
          </p>
        </CardContent>
      </Card>
    </Shell>
  )
}
