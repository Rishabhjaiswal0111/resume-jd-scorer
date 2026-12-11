import { Check, ChevronDown } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/input'
import { ProgressBar } from '@/components/ui/progress'
import { cn } from '@/lib/utils'

import { useSavePractice, type PracticeQuestion, type PracticeView } from './api'

// The match page's words, so the two tabs read as one story.
const GROUPS: { focus: PracticeQuestion['focus']; title: string }[] = [
  { focus: 'prepare', title: 'To work on' },
  { focus: 'show', title: 'Strengths' },
  { focus: 'general', title: 'Always asked' },
]
const NOTES_MAX = 4000

function Tick({ question, base }: { question: PracticeQuestion; base: string }) {
  const save = useSavePractice(base)
  const done = save.isPending ? !question.practised : question.practised
  return (
    <button
      type="button"
      role="checkbox"
      aria-checked={done}
      aria-label={`Practised: ${question.question}`}
      disabled={save.isPending}
      onClick={() => save.mutate({ key: question.key, body: { practised: !question.practised } })}
      className={cn(
        'mt-0.5 grid size-5 shrink-0 place-items-center rounded-full border transition-colors',
        done ? 'border-score-strong bg-score-strong text-white' : 'hover:border-primary',
      )}
    >
      {done && <Check className="size-3.5" aria-hidden />}
    </button>
  )
}

function Notes({ question, base }: { question: PracticeQuestion; base: string }) {
  const save = useSavePractice(base)
  const [text, setText] = useState(question.notes ?? '')
  const changed = text.trim() !== (question.notes ?? '')
  const id = `notes-${question.key}`
  return (
    <div className="space-y-2">
      <label htmlFor={id} className="text-xs font-medium text-muted-foreground">
        Your answer (only you see it)
      </label>
      <Textarea
        id={id}
        rows={4}
        maxLength={NOTES_MAX}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <div className="flex items-center gap-3">
        <Button
          size="sm"
          variant="outline"
          disabled={!changed}
          pending={save.isPending}
          pendingText="Saving…"
          onClick={() => save.mutate({ key: question.key, body: { notes: text } })}
        >
          Save
        </Button>
        {save.isError && (
          <p role="alert" className="text-xs text-destructive">
            {save.error.message}
          </p>
        )}
      </div>
    </div>
  )
}

function Row({
  question,
  base,
  notes,
}: {
  question: PracticeQuestion
  base: string
  notes: boolean
}) {
  const [open, setOpen] = useState(false)
  return (
    <li className="space-y-3 px-3 py-3 sm:px-4">
      <div className="flex items-start gap-3">
        <Tick question={question} base={base} />
        <button
          type="button"
          className="flex min-w-0 flex-1 items-start gap-2 text-left text-sm"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          <span className="min-w-0 flex-1 space-y-0.5">
            <span
              className={cn('block font-medium', question.practised && 'text-muted-foreground')}
            >
              {question.question}
            </span>
            {question.requirement && (
              <span className="block text-xs text-muted-foreground">{question.requirement}</span>
            )}
          </span>
          <ChevronDown
            className={cn('mt-0.5 size-4 shrink-0 transition-transform', open && 'rotate-180')}
            aria-hidden
          />
        </button>
      </div>
      {open && (
        <div className="space-y-4 pl-8">
          {question.good_answer.length > 0 && (
            <div className="space-y-1">
              <p className="text-xs font-medium text-muted-foreground">A good answer shows</p>
              <ul className="list-disc space-y-1 pl-5 text-sm">
                {question.good_answer.map((point) => (
                  <li key={point}>{point}</li>
                ))}
              </ul>
            </div>
          )}
          {question.focus !== 'general' && question.found && (
            <p className="text-sm">
              <span className="text-xs font-medium text-muted-foreground">Your resume: </span>
              {question.found}
            </p>
          )}
          {notes ? (
            <Notes question={question} base={base} />
          ) : (
            <p className="text-xs text-muted-foreground">
              Notes are on{' '}
              <Link to="/my/plan" className="font-medium text-primary hover:underline">
                Standard
              </Link>
            </p>
          )}
        </div>
      )}
    </li>
  )
}

/** A candidate's likely interview questions for a job, what their resume doesn't show first.
 * `base`: the job's API path (a published job's or one the student added). */
export function PracticeList({ view, base }: { view: PracticeView; base: string }) {
  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <p className="text-sm font-medium">
          Practised {view.practised} of {view.total}
        </p>
        <ProgressBar value={view.practised} max={view.total} label="Questions practised" />
      </div>
      {GROUPS.map((group) => {
        const items = view.questions.filter((q) => q.focus === group.focus)
        if (!items.length) return null
        return (
          <section key={group.focus} className="space-y-2" aria-label={group.title}>
            <h3 className="flex items-center gap-2 text-sm font-medium">
              {group.title}
              <Badge tone="outline">{items.length}</Badge>
            </h3>
            <ul className="divide-y rounded-lg border">
              {items.map((q) => (
                <Row key={q.key} question={q} base={base} notes={view.notes_allowed !== false} />
              ))}
            </ul>
          </section>
        )
      })}
      {(view.locked ?? 0) > 0 && (
        <p className="text-sm text-muted-foreground">
          {view.locked} more question{view.locked === 1 ? '' : 's'} on{' '}
          <Link to="/my/plan" className="font-medium text-primary hover:underline">
            Standard
          </Link>
        </p>
      )}
    </div>
  )
}
