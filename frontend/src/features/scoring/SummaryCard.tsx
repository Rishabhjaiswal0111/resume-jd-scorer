import { useScoreDisplay } from '@/components/score/score-display'
import { ScoreRing } from '@/components/score/score-ring'
import { VerdictBadge } from '@/components/score/verdict-badge'
import { Card, CardContent } from '@/components/ui/card'
import { Stat } from '@/components/ui/stat'

import type { RunDetail } from './api'

/** The headline: score, role, verdict, one-line summary and a few counts. */
export function SummaryCard({ run, strengths }: { run: RunDetail; strengths: number }) {
  const mustHaves = run.criteria.filter(
    (c) => c.operator === 'must_have' && c.outcome !== 'Unknown',
  )
  const met = mustHaves.filter((c) => c.outcome === 'Full Pass').length
  // Numbers hidden: the ring carries the verdict in words, so no badge beside the title.
  const { showNumbers } = useScoreDisplay()
  return (
    <Card>
      {/* Phones: ring beside the title, summary and counts full width below.
          sm+: ring on the left of everything. */}
      <CardContent className="grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-4 gap-y-3 pt-4 sm:gap-x-6 sm:pt-6">
        <ScoreRing score={run.score} verdict={run.verdict} className="sm:row-span-2" />
        <div className="space-y-1 sm:self-end">
          <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
            {showNumbers ? 'Match score' : 'Match'}
          </p>
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <h2 className="text-xl font-semibold">{run.role_title}</h2>
            {showNumbers && <VerdictBadge verdict={run.verdict} />}
          </div>
        </div>
        <div className="col-span-2 space-y-3 sm:col-span-1 sm:col-start-2 sm:self-start">
          {run.role_overlap && (
            <p className="text-sm text-muted-foreground">{run.role_overlap.summary}</p>
          )}
          <dl className="grid grid-cols-3 gap-4 border-t pt-3 sm:max-w-md">
            <Stat label="Must-haves" value={`${met} / ${mustHaves.length}`} />
            <Stat label="Strengths" value={strengths} />
            <Stat label="To verify" value={run.screening.length} />
          </dl>
        </div>
      </CardContent>
    </Card>
  )
}
