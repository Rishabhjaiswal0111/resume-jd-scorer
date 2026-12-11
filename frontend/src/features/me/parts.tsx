import {
  CircleCheck,
  CircleHelp,
  CircleMinus,
  CircleX,
  FileText,
  Pencil,
  Trash2,
} from 'lucide-react'
import { useState, type FormEvent } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { DocumentPreview } from '@/components/ui/document-preview'
import { Field } from '@/components/ui/field'
import { FilesDropzone } from '@/components/ui/files-dropzone'
import { Select } from '@/components/ui/select'
import { WorkInProgress } from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'
import { ScoreRing } from '@/components/score/score-ring'
import { VerdictBadge } from '@/components/score/verdict-badge'
import { formatDate, formatDateTime } from '@/lib/format'
import { usePrograms } from '@/lib/programs'
import { cn } from '@/lib/utils'

import {
  isChecking,
  resumeFileProblem,
  useAddResume,
  useMyProfile,
  useMyResumes,
  useRemoveResume,
  useResumeLimit,
  useResumePreview,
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
  const programs = usePrograms()
  if (!profile.data) return null
  const p = profile.data
  function submit(event: FormEvent) {
    event.preventDefault()
    save.mutate({ program_id: program || null }, { onSuccess: () => setEditing(false) })
  }
  return (
    <Card>
      <CardContent className="space-y-3 pt-4 sm:pt-6">
        <div className="flex items-start gap-3">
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
                setProgram(p.program_id ?? '')
                setEditing(true)
              }}
            >
              <Pencil aria-hidden />
              {p.program ? 'Edit' : 'Add programme'}
            </Button>
          )}
        </div>
        {editing && (
          <form onSubmit={submit} className="flex flex-col gap-2 sm:flex-row sm:items-end">
            <Field id="profile-program" label="Programme" className="flex-1 space-y-1.5">
              <Select
                id="profile-program"
                value={program}
                onChange={(e) => setProgram(e.target.value)}
              >
                <option value="" disabled>
                  Pick your programme
                </option>
                {programs.data?.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.name}
                  </option>
                ))}
              </Select>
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

/** One resume as we read it: the PDF (or its text on phones), loaded when opened. */
function ResumePreviewPanel({ id }: { id: string }) {
  const preview = useResumePreview(id)
  if (preview.isPending) return <Skeleton className="h-40" />
  if (preview.isError)
    return (
      <p role="alert" className="text-sm text-destructive">
        {preview.error.message}
      </p>
    )
  return (
    <DocumentPreview
      title={preview.data.filename}
      src={`/api/v1/me/resumes/${id}/file`}
      isPdf
      text={preview.data.text}
    />
  )
}

/** Your resumes: one default, more for particular jobs; add one, look at one, change the
 * default or remove one. PDF only: checked here before uploading, and again by the API. */
export function ResumesCard() {
  const resumes = useMyResumes()
  const add = useAddResume()
  const setDefault = useSetDefaultResume()
  const remove = useRemoveResume()
  const keeps = useResumeLimit()
  const [makeDefault, setMakeDefault] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const list = resumes.data ?? []

  function upload(files: File[]) {
    setNote(null)
    const why = resumeFileProblem(files)
    setProblem(why)
    const file = files[0]
    if (why || !file) return
    const before = new Set(list.map((r) => r.id))
    add.mutate(
      { file, makeDefault },
      {
        onSuccess: (r) =>
          setNote(before.has(r.id) ? `${r.filename} is already in your resumes.` : null),
      },
    )
  }

  function removeOne(id: string, filename: string) {
    if (!window.confirm(`Remove ${filename}? Jobs you checked with it keep it.`)) return
    if (open === id) setOpen(null)
    remove.mutate(id)
  }

  const error = problem ?? (add.error ?? setDefault.error ?? remove.error)?.message
  return (
    <Card>
      <CardContent className="space-y-3 pt-4 sm:pt-6">
        <p className="text-sm font-medium">Resumes</p>
        {list.length > 0 && (
          <ul className="divide-y rounded-lg border">
            {list.map((r) => (
              <li key={r.id} className="space-y-3 px-3 py-2 text-sm">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{r.filename}</span>
                    <span className="block text-xs text-muted-foreground">
                      {formatDate(r.uploaded_at)}
                      {r.jobs ? ` · ${r.jobs} job${r.jobs === 1 ? '' : 's'}` : ''}
                    </span>
                  </span>
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-expanded={open === r.id}
                    onClick={() => setOpen(open === r.id ? null : r.id)}
                  >
                    {open === r.id ? 'Hide' : 'Preview'}
                  </Button>
                  {r.is_default ? (
                    <Badge tone="accent">Default</Badge>
                  ) : (
                    <>
                      <Button
                        size="sm"
                        variant="ghost"
                        pending={setDefault.isPending && setDefault.variables === r.id}
                        disabled={setDefault.isPending}
                        onClick={() => setDefault.mutate(r.id)}
                      >
                        Make default
                      </Button>
                      <Button
                        size="icon"
                        variant="ghost"
                        aria-label={`Remove ${r.filename}`}
                        pending={remove.isPending && remove.variables === r.id}
                        disabled={remove.isPending}
                        onClick={() => removeOne(r.id, r.filename)}
                      >
                        <Trash2 className="size-4" aria-hidden />
                      </Button>
                    </>
                  )}
                </div>
                {open === r.id && <ResumePreviewPanel id={r.id} />}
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
              single
              label={list.length ? 'Add another resume' : 'Add your resume'}
              hint={
                keeps === 1 && list.length > 0
                  ? 'PDF only, up to 10 MB · your plan keeps one: this replaces it'
                  : 'PDF only, up to 10 MB'
              }
              accept="application/pdf,.pdf"
              onFiles={upload}
            />
            {list.length > 0 && keeps !== 1 && (
              <label className="flex items-center gap-2 text-sm text-muted-foreground">
                <input
                  type="checkbox"
                  className="size-4 accent-primary"
                  checked={makeDefault}
                  onChange={(e) => setMakeDefault(e.target.checked)}
                />
                Make it my default
              </label>
            )}
          </>
        )}
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
        {note && !error && (
          <p role="status" className="text-sm text-muted-foreground">
            {note}
          </p>
        )}
      </CardContent>
    </Card>
  )
}

/** The short form on the jobs list: a score, "Checking…", or nothing yet. */
export function MatchSummary({ match }: { match: MatchBrief | null | undefined }) {
  if (!match) return <span className="text-sm text-primary">Check my match</span>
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

/** The candidate's own result: score and one line, then what to work on; every
 * requirement is one click away. */
export function MatchResult({ match }: { match: MatchView }) {
  const [all, setAll] = useState(false)
  if (isChecking(match))
    return <WorkInProgress title="Checking your resume…" detail="Usually under a minute." />
  if (match.status === 'failed')
    return (
      <p role="alert" className="text-sm text-destructive">
        {match.message}
      </p>
    )
  const met = match.requirements.filter((r) => r.outcome === 'met').length
  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
        <ScoreRing score={match.score} verdict={match.verdict} />
        <div className="space-y-1">
          <VerdictBadge verdict={match.verdict} />
          {match.summary && <p className="text-sm">{match.summary}</p>}
          <p className="text-xs text-muted-foreground">
            {match.resume_filename} · {formatDateTime(match.checked_at)}
          </p>
        </div>
      </div>
      <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
        <Points title="To work on" items={match.gaps.slice(0, 3)} />
        <Points title="Strengths" items={match.strengths.slice(0, 3)} />
      </div>
      {match.requirements.length > 0 && (
        <section className="space-y-2">
          <button
            type="button"
            className="text-sm font-medium hover:text-primary"
            aria-expanded={all}
            onClick={() => setAll(!all)}
          >
            Requirements: {met} of {match.requirements.length} met {all ? '▴' : '▾'}
          </button>
          {all && (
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
          )}
        </section>
      )}
    </div>
  )
}

/** One line on the jobs page: the default resume and programme; the library and the
 * programme edit open from "Manage". With no resume yet, the upload shows straight away. */
export function AccountBar() {
  const resumes = useMyResumes()
  const profile = useMyProfile()
  const [open, setOpen] = useState(false)
  if (!resumes.data || !profile.data) return null
  const current = resumes.data.find((r) => r.is_default)
  if (!current) return <ResumesCard />
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border bg-card px-4 py-3 text-sm">
        <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden />
        <span className="min-w-0 flex-1 truncate">
          <span className="font-medium">{current.filename}</span>
          {profile.data.program && (
            <span className="text-muted-foreground"> · {profile.data.program}</span>
          )}
        </span>
        <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? 'Done' : 'Manage'}
        </Button>
      </div>
      {open && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 [&>*]:min-w-0">
          <ResumesCard />
          <ProfileCard />
        </div>
      )}
    </div>
  )
}
