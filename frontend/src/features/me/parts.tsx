import {
  CircleCheck,
  CircleHelp,
  CircleMinus,
  CircleX,
  FileText,
  Pencil,
  UserRound,
} from 'lucide-react'
import { useState, type FormEvent } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Field } from '@/components/ui/field'
import { FilesDropzone } from '@/components/ui/files-dropzone'
import { Input } from '@/components/ui/input'
import { WorkInProgress } from '@/components/ui/progress'
import { ScoreRing } from '@/components/score/score-ring'
import { VerdictBadge } from '@/components/score/verdict-badge'
import { formatDateTime } from '@/lib/format'
import { cn } from '@/lib/utils'

import {
  isChecking,
  useAddResume,
  useMyProfile,
  useMyResumes,
  useSetDefaultResume,
  useUpdateProfile,
  type MatchBrief,
  type MatchView,
} from './api'

/** A requirement's outcome in the candidate's words (same icons and colours as the team's). */
const OUTCOME = {
  met: { Icon: CircleCheck, className: 'text-score-strong', label: 'You meet this' },
  partly: { Icon: CircleMinus, className: 'text-score-medium', label: 'Partly' },
  missing: { Icon: CircleX, className: 'text-score-weak', label: 'Not shown in your resume' },
  unclear: { Icon: CircleHelp, className: 'text-muted-foreground', label: 'Not clear' },
} as const

/** Your name and degree / programme: the hiring team sees both with your applications. */
export function ProfileCard() {
  const profile = useMyProfile()
  const save = useUpdateProfile()
  const [editing, setEditing] = useState(false)
  const [program, setProgram] = useState('')
  if (!profile.data) return null
  const p = profile.data
  function submit(event: FormEvent) {
    event.preventDefault()
    save.mutate({ program: program.trim() || null }, { onSuccess: () => setEditing(false) })
  }
  return (
    <Card>
      <CardContent className="space-y-3 pt-4 sm:pt-6">
        <div className="flex items-start gap-3">
          <UserRound className="mt-0.5 size-5 shrink-0 text-muted-foreground" aria-hidden />
          <div className="min-w-0 flex-1 space-y-0.5">
            <p className="text-sm font-medium">{p.name}</p>
            <p className="text-sm break-all text-muted-foreground">
              {p.email}
              {p.program ? ` · ${p.program}` : ''}
            </p>
          </div>
          {!editing && (
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setProgram(p.program ?? '')
                setEditing(true)
              }}
            >
              <Pencil aria-hidden />
              {p.program ? 'Edit programme' : 'Add programme'}
            </Button>
          )}
        </div>
        {editing && (
          <form onSubmit={submit} className="flex flex-col gap-2 sm:flex-row sm:items-end">
            <Field
              id="profile-program"
              label="Degree / programme"
              hint="e.g. MBA 2027 · Marketing. The hiring team sees it."
              className="flex-1 space-y-1.5"
            >
              <Input
                id="profile-program"
                value={program}
                maxLength={120}
                onChange={(e) => setProgram(e.target.value)}
              />
            </Field>
            <div className="flex gap-2">
              <Button type="submit" pending={save.isPending} pendingText="Saving…">
                Save
              </Button>
              <Button type="button" variant="ghost" onClick={() => setEditing(false)}>
                Cancel
              </Button>
            </div>
          </form>
        )}
        {save.isError && (
          <p role="alert" className="text-sm text-destructive">
            {save.error.message}
          </p>
        )}
      </CardContent>
    </Card>
  )
}

/** Your resumes: one default, more for particular jobs; add one or change the default. */
export function ResumesCard() {
  const resumes = useMyResumes()
  const add = useAddResume()
  const setDefault = useSetDefaultResume()
  const [makeDefault, setMakeDefault] = useState(false)
  const list = resumes.data ?? []
  return (
    <Card>
      <CardContent className="space-y-3 pt-4 sm:pt-6">
        <div className="flex items-start gap-3">
          <FileText className="mt-0.5 size-5 shrink-0 text-muted-foreground" aria-hidden />
          <div className="min-w-0 flex-1 space-y-0.5">
            <p className="text-sm font-medium">Your resumes</p>
            <p className="text-sm text-muted-foreground">
              {list.length
                ? 'Jobs are checked with your default unless you pick another for a job.'
                : 'Add your resume (PDF) to check how it matches each job.'}
            </p>
          </div>
        </div>
        {list.length > 0 && (
          <ul className="divide-y rounded-lg border">
            {list.map((r) => (
              <li
                key={r.id}
                className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-sm"
              >
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{r.filename}</span>
                  <span className="block text-xs break-words text-muted-foreground">
                    Added {formatDateTime(r.uploaded_at)}
                    {r.jobs ? ` · used for ${r.jobs} job${r.jobs === 1 ? '' : 's'}` : ''}
                    {r.headline ? ` · ${r.headline}` : ''}
                  </span>
                </span>
                {r.is_default ? (
                  <Badge tone="accent">Default</Badge>
                ) : (
                  <Button
                    size="sm"
                    variant="ghost"
                    pending={setDefault.isPending && setDefault.variables === r.id}
                    disabled={setDefault.isPending}
                    onClick={() => setDefault.mutate(r.id)}
                  >
                    Make default
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
        {add.isPending ? (
          <WorkInProgress title="Reading your resume…" />
        ) : (
          <>
            <FilesDropzone
              compact
              label={list.length ? 'Add another resume' : 'Add your resume'}
              hint="PDF, up to 10 MB."
              accept="application/pdf,.pdf"
              onFiles={(files) => files[0] && add.mutate({ file: files[0], makeDefault })}
            />
            {list.length > 0 && (
              <label className="flex items-center gap-2 text-sm text-muted-foreground">
                <input
                  type="checkbox"
                  className="size-4 accent-primary"
                  checked={makeDefault}
                  onChange={(e) => setMakeDefault(e.target.checked)}
                />
                Make the new one my default
              </label>
            )}
          </>
        )}
        {(add.error ?? setDefault.error) && (
          <p role="alert" className="text-sm text-destructive">
            {(add.error ?? setDefault.error)?.message}
          </p>
        )}
      </CardContent>
    </Card>
  )
}

/** The short form on the jobs list: a score, "Checking…", or nothing yet. */
export function MatchSummary({ match }: { match: MatchBrief | null | undefined }) {
  if (!match) return <span className="text-sm text-muted-foreground">Not checked</span>
  if (isChecking(match)) return <Badge tone="accent">Checking…</Badge>
  if (match.status === 'failed') return <Badge tone="danger">Couldn’t check</Badge>
  return (
    <span className="flex items-center gap-2">
      <ScoreRing score={match.score} verdict={match.verdict} size="sm" />
      <VerdictBadge verdict={match.verdict} />
    </span>
  )
}

function Points({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null
  return (
    <section className="space-y-2">
      <h3 className="text-sm font-medium">{title}</h3>
      <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
        {items.map((text) => (
          <li key={text}>{text}</li>
        ))}
      </ul>
    </section>
  )
}

/** The candidate's own result: score, what they meet and miss, per requirement. */
export function MatchResult({ match }: { match: MatchView }) {
  if (isChecking(match))
    return (
      <WorkInProgress
        title="Checking your resume against this job…"
        detail="Usually under a minute. You can leave this page; the result stays here."
      />
    )
  if (match.status === 'failed')
    return (
      <p role="alert" className="text-sm text-destructive">
        {match.message}
      </p>
    )
  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
        <ScoreRing score={match.score} verdict={match.verdict} />
        <div className="space-y-1">
          <VerdictBadge verdict={match.verdict} />
          {match.summary && <p className="text-sm">{match.summary}</p>}
          <p className="text-xs text-muted-foreground">
            Checked {formatDateTime(match.checked_at)} with {match.resume_filename}
          </p>
        </div>
      </div>
      <div className="grid gap-6 md:grid-cols-2">
        {/* The top few only: every requirement is listed in full below. */}
        <Points title="Your top strengths for this job" items={match.strengths.slice(0, 3)} />
        <Points title="Top gaps to work on" items={match.gaps.slice(0, 3)} />
      </div>
      {match.requirements.length > 0 && (
        <section className="space-y-2">
          <h3 className="text-sm font-medium">What the job asks for</h3>
          <ul className="divide-y rounded-lg border">
            {match.requirements.map((r) => {
              const o = OUTCOME[r.outcome]
              return (
                <li key={r.name} className="flex items-start gap-3 px-3 py-2.5 text-sm">
                  <o.Icon className={cn('mt-0.5 size-5 shrink-0', o.className)} aria-hidden />
                  <span className="min-w-0 flex-1 space-y-0.5">
                    <span className="block font-medium">
                      {r.name}
                      {r.importance === 'high' && (
                        <Badge tone="outline" className="ml-2 align-middle">
                          Key
                        </Badge>
                      )}
                    </span>
                    <span className="block text-muted-foreground">
                      {o.label}
                      {r.found && r.outcome !== 'missing' && ` · ${r.found}`}
                    </span>
                  </span>
                </li>
              )
            })}
          </ul>
        </section>
      )}
    </div>
  )
}
