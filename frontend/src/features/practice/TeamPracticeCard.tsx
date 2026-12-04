import { ChevronDown, RotateCcw } from 'lucide-react'
import { useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { WorkInProgress } from '@/components/ui/progress'
import { cn } from '@/lib/utils'

import { isWriting, useRetryPractice, useTeamPractice } from './api'

/** The likely interview questions this job's candidates practise (team view). */
export function TeamPracticeCard({ jobId }: { jobId: string }) {
  const practice = useTeamPractice(jobId)
  const retry = useRetryPractice(jobId)
  const [open, setOpen] = useState(false)
  const view = practice.data
  if (!view || view.status === 'none') return null
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          Practice questions
          {!view.shown && <Badge tone="outline">Not shown</Badge>}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {isWriting(view.status) && <WorkInProgress title="Writing questions…" />}
        {view.status === 'failed' && (
          <div className="flex flex-wrap items-center gap-3">
            <p role="alert" className="min-w-0 flex-1 text-sm text-destructive">
              Couldn’t write the questions{view.error_message ? `: ${view.error_message}` : '.'}
            </p>
            <Button
              variant="outline"
              size="sm"
              onClick={() => retry.mutate()}
              pending={retry.isPending}
              pendingText="Retrying…"
            >
              <RotateCcw aria-hidden />
              Retry
            </Button>
          </div>
        )}
        {retry.isError && <p className="text-sm text-destructive">{retry.error.message}</p>}
        {view.questions.length > 0 && (
          <>
            <button
              type="button"
              className="flex items-center gap-1.5 text-sm font-medium hover:text-primary"
              aria-expanded={open}
              onClick={() => setOpen(!open)}
            >
              {view.questions.length} questions
              <ChevronDown
                className={cn('size-4 transition-transform', open && 'rotate-180')}
                aria-hidden
              />
            </button>
            {open && (
              <ol className="list-decimal space-y-3 pl-5 text-sm">
                {view.questions.map((q) => (
                  <li key={q.key} className="space-y-0.5">
                    <span className="block">{q.question}</span>
                    <span className="block text-xs text-muted-foreground">
                      {q.requirement ?? 'Always asked'}
                    </span>
                  </li>
                ))}
              </ol>
            )}
          </>
        )}
      </CardContent>
    </Card>
  )
}
