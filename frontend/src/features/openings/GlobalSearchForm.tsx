import { FlaskConical } from 'lucide-react'
import { useId, useState, type FormEvent } from 'react'

import { Button } from '@/components/ui/button'
import { Field } from '@/components/ui/field'
import { Input, Textarea } from '@/components/ui/input'

import { monthlyCredits, useTryGlobalSearch, type GlobalSearchFields } from './global-search-api'
import { TestOutcome } from './TestOutcome'

/**
 * Edit Global search: the searches (one per line), how deep and how often.
 * Test runs the first search, 1 page (1 credit, or none if it ran recently).
 */
export function GlobalSearchForm(props: {
  initial: GlobalSearchFields
  maxAgeDays: number
  saving: boolean
  error: string | null
  onSubmit: (fields: GlobalSearchFields) => void
  onCancel: () => void
}) {
  const id = useId()
  const [f, setF] = useState<GlobalSearchFields>(props.initial)
  const test = useTryGlobalSearch()

  function set<K extends keyof GlobalSearchFields>(key: K, value: GlobalSearchFields[K]) {
    setF((prev) => ({ ...prev, [key]: value }))
    test.reset()
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    props.onSubmit({ ...f, queries: f.queries.filter((q) => q.trim()) })
  }

  return (
    <form onSubmit={submit} className="space-y-5">
      <Field
        id={`${id}-queries`}
        label="Searches"
        hint="One per line: a role title, e.g. “graduate engineer trainee”"
      >
        <Textarea
          id={`${id}-queries`}
          rows={4}
          required
          value={f.queries.join('\n')}
          onChange={(e) => set('queries', e.target.value.split('\n'))}
        />
      </Field>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Field id={`${id}-pages`} label="Pages per search" hint="10 jobs a page; 1 page = 1 credit">
          <Input
            id={`${id}-pages`}
            type="number"
            min={1}
            max={5}
            value={f.pages_per_query ?? 1}
            onChange={(e) => set('pages_per_query', Number(e.target.value) || 1)}
          />
        </Field>
        <Field id={`${id}-every`} label="Runs every (hours)" hint="6 to 336">
          <Input
            id={`${id}-every`}
            type="number"
            min={6}
            max={336}
            value={f.every_hours ?? 72}
            onChange={(e) => set('every_hours', Number(e.target.value) || 72)}
          />
        </Field>
      </div>

      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          className="size-4 accent-primary"
          checked={f.enabled ?? true}
          onChange={(e) => set('enabled', e.target.checked)}
        />
        Run on its schedule
      </label>
      <p className="text-sm text-muted-foreground">At most {monthlyCredits(f)} credits a month.</p>

      {test.data && <TestOutcome result={test.data} maxAgeDays={props.maxAgeDays} credits />}
      {test.isError && (
        <p role="alert" className="text-sm text-destructive">
          {test.error.message}
        </p>
      )}
      {props.error && (
        <p role="alert" className="text-sm text-destructive">
          {props.error}
        </p>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          variant="outline"
          disabled={!f.queries.some((q) => q.trim())}
          pending={test.isPending}
          pendingText="Searching…"
          onClick={() => test.mutate({ ...f, queries: f.queries.filter((q) => q.trim()) })}
        >
          <FlaskConical aria-hidden />
          Test
        </Button>
        <Button type="submit" pending={props.saving} pendingText="Saving…">
          Save changes
        </Button>
        <Button type="button" variant="ghost" onClick={props.onCancel}>
          Cancel
        </Button>
        <span className="text-xs text-muted-foreground">
          Test runs the first search, 1 page: 1 credit, or none if run recently.
        </span>
      </div>
    </form>
  )
}
