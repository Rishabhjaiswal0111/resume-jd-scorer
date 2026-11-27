import { Flag } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/components/ui/button'

import { useReportItem, type ReportReason } from './api'

const REASONS: { value: ReportReason; label: string }[] = [
  { value: 'not_relevant', label: 'Not relevant' },
  { value: 'inappropriate', label: 'Inappropriate' },
  { value: 'misleading', label: 'Misleading' },
  { value: 'broken', label: "Doesn't work" },
]

/** "Report" next to a video / article on the candidate's page. */
export function ReportItem({
  base,
  item,
  onReported,
}: {
  /** The portal's API path (linkPortal / accountPortal). */
  base: string
  item: { id: string; title: string }
  onReported: (id: string) => void
}) {
  const [open, setOpen] = useState(false)
  const report = useReportItem(base)
  if (!open)
    return (
      <Button
        size="sm"
        variant="ghost"
        className="h-7 shrink-0 px-2 text-xs text-muted-foreground"
        onClick={() => setOpen(true)}
        aria-label={`Report: ${item.title}`}
        data-track-label={`Report: ${item.title}`}
      >
        <Flag aria-hidden />
        Report
      </Button>
    )
  return (
    <div
      role="group"
      aria-label={`Why are you reporting "${item.title}"?`}
      className="flex flex-wrap items-center justify-end gap-1"
    >
      {REASONS.map((r) => (
        <Button
          key={r.value}
          size="sm"
          variant="outline"
          className="h-7 px-2 text-xs"
          disabled={report.isPending}
          pending={report.isPending && report.variables?.reason === r.value}
          onClick={() =>
            report.mutate(
              { item_id: item.id, reason: r.value },
              { onSuccess: () => onReported(item.id) },
            )
          }
        >
          {r.label}
        </Button>
      ))}
      <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" onClick={() => setOpen(false)}>
        Cancel
      </Button>
      {report.isError && (
        <span role="alert" className="w-full text-right text-xs text-destructive">
          {report.error.message}
        </span>
      )}
    </div>
  )
}
