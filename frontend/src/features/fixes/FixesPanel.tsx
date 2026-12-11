import { Wand2 } from 'lucide-react'
import { Link } from 'react-router'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { WorkInProgress } from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'
import { ApiError } from '@/lib/api/client'

import { isWritingFixes, useFixes, useRequestFixes, type ResumeFix } from './api'

const OUTCOME = { missing: 'Missing', partly: 'Partly shown', unclear: 'Not clear' } as const
const TONE = { missing: 'weak', partly: 'medium', unclear: 'outline' } as const

function FixRow({ fix }: { fix: ResumeFix }) {
  return (
    <li className="space-y-1.5 px-4 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium">{fix.requirement}</span>
        <Badge tone={TONE[fix.outcome]}>{OUTCOME[fix.outcome]}</Badge>
      </div>
      <p className="text-sm">{fix.suggestion}</p>
      <p className="text-xs text-muted-foreground">
        {fix.place && <>{fix.place} · </>}
        {fix.only_if}
      </p>
    </li>
  )
}

/** How to fix my resume for this job: asked for once, written in the background. */
export function FixesPanel({ base, scored }: { base: string; scored: boolean }) {
  const fixes = useFixes(base, scored)
  const ask = useRequestFixes(base)
  if (!scored) return <EmptyState title="Check your match first" />
  if (fixes.isPending) return <Skeleton className="h-40" />
  if (fixes.isError) {
    const notInPlan = fixes.error instanceof ApiError && fixes.error.code === 'FEATURE_NOT_IN_PLAN'
    return (
      <EmptyState
        title={notInPlan ? 'Not on your institute’s plan' : 'Couldn’t load'}
        description={notInPlan ? undefined : fixes.error.message}
      />
    )
  }
  const view = fixes.data
  if (view.status === 'none' || view.status === 'failed')
    return (
      <Card>
        <CardContent className="space-y-3 pt-4 sm:pt-6">
          {view.message && <p className="text-sm text-destructive">{view.message}</p>}
          <p className="text-sm text-muted-foreground">
            What to add for each requirement your resume doesn’t show yet. Only what’s true.
          </p>
          <Button onClick={() => ask.mutate()} pending={ask.isPending} pendingText="Asking…">
            <Wand2 aria-hidden />
            {view.status === 'failed' ? 'Try again' : 'Show how to fix my resume'}
          </Button>
          {ask.isError && (
            <p role="alert" className="text-sm text-destructive">
              {ask.error.message}
            </p>
          )}
        </CardContent>
      </Card>
    )
  if (isWritingFixes(view.status)) return <WorkInProgress title="Writing fixes for this job…" />
  if (!view.fixes.length && !view.locked)
    return <EmptyState title="Nothing to fix" description="Your resume shows every requirement." />
  return (
    <Card>
      <ul className="divide-y">
        {view.fixes.map((f) => (
          <FixRow key={f.key} fix={f} />
        ))}
      </ul>
      {view.locked > 0 && (
        <p className="border-t px-4 py-3 text-sm text-muted-foreground">
          {view.locked} more fix{view.locked === 1 ? '' : 'es'} on{' '}
          <Link to="/my/plan" className="font-medium text-primary hover:underline">
            Standard
          </Link>
        </p>
      )}
    </Card>
  )
}
