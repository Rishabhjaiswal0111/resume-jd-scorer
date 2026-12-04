import { useId, useState, type FormEvent } from 'react'

import { Button } from '@/components/ui/button'
import { Field } from '@/components/ui/field'
import { Input, Textarea } from '@/components/ui/input'
import { Select } from '@/components/ui/select'

import type { OpeningCreate, OpeningInput } from './api'
import { dayFromToday, JOB_TYPES, MIN_DESCRIPTION_CHARS } from './opening-fields'

/**
 * An opening added by hand: one the team heard of directly (a company's HR, a referral,
 * a campus drive). Candidates read it on the jobs page and apply through the link.
 */
export function OpeningForm<T extends OpeningInput>(props: {
  initial: T
  sectors: string[]
  submitLabel: string
  saving: boolean
  error: string | null
  onSubmit: (fields: T) => void
  onCancel?: () => void
}) {
  const id = useId()
  const [f, setF] = useState<T>(props.initial)
  const set = <K extends keyof T>(key: K, value: T[K]) =>
    setF((prev) => ({ ...prev, [key]: value }))
  const length = f.description.trim().length
  const withPublish = 'publish' in f

  function submit(event: FormEvent) {
    event.preventDefault()
    props.onSubmit(f)
  }

  return (
    <form onSubmit={submit} className="space-y-5">
      <Field id={`${id}-title`} label="Job title">
        <Input
          id={`${id}-title`}
          required
          minLength={3}
          maxLength={200}
          value={f.title}
          onChange={(e) => set('title', e.target.value)}
          placeholder="e.g. Management Trainee – Sales"
        />
      </Field>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Field id={`${id}-company`} label="Company">
          <Input
            id={`${id}-company`}
            required
            minLength={2}
            maxLength={120}
            value={f.company}
            onChange={(e) => set('company', e.target.value)}
          />
        </Field>
        <Field id={`${id}-sector`} label="Sector" hint="Pick one or type a new one">
          <Input
            id={`${id}-sector`}
            required
            minLength={2}
            maxLength={80}
            list={`${id}-sectors`}
            value={f.sector}
            onChange={(e) => set('sector', e.target.value)}
          />
          <datalist id={`${id}-sectors`}>
            {props.sectors.map((s) => (
              <option key={s} value={s} />
            ))}
          </datalist>
        </Field>
        <Field id={`${id}-location`} label="Location">
          <Input
            id={`${id}-location`}
            required
            minLength={2}
            maxLength={200}
            value={f.location}
            onChange={(e) => set('location', e.target.value)}
            placeholder="e.g. Mumbai, Maharashtra"
          />
        </Field>
        <Field id={`${id}-type`} label="Job type">
          <Select
            id={`${id}-type`}
            className="w-full"
            value={f.employment_type ?? ''}
            onChange={(e) => set('employment_type', e.target.value || null)}
          >
            <option value="">Not stated</option>
            {JOB_TYPES.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </Select>
        </Field>
        <Field
          id={`${id}-url`}
          label="Where candidates apply"
          hint="The company’s application page or form"
        >
          <Input
            id={`${id}-url`}
            type="url"
            required
            maxLength={2000}
            value={f.url}
            onChange={(e) => set('url', e.target.value)}
            placeholder="https://…"
          />
        </Field>
        <Field id={`${id}-closes`} label="Last day to apply">
          <Input
            id={`${id}-closes`}
            type="date"
            required
            min={dayFromToday(0)}
            value={f.closes_on}
            onChange={(e) => set('closes_on', e.target.value)}
          />
        </Field>
      </div>

      <Field
        id={`${id}-description`}
        label="Job description"
        hint={
          length < MIN_DESCRIPTION_CHARS
            ? `At least ${MIN_DESCRIPTION_CHARS} characters (${length} so far): the role, who it suits, eligibility`
            : 'Plain text. Line breaks are kept.'
        }
      >
        <Textarea
          id={`${id}-description`}
          required
          rows={10}
          maxLength={20_000}
          value={f.description}
          onChange={(e) => set('description', e.target.value)}
        />
      </Field>

      {withPublish && (
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={(f as OpeningCreate).publish ?? true}
            onChange={(e) => setF((prev) => ({ ...prev, publish: e.target.checked }))}
            className="size-4 accent-primary"
          />
          Publish it on the candidate jobs page now
        </label>
      )}

      {props.error && (
        <p role="alert" className="text-sm text-destructive">
          {props.error}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button
          type="submit"
          disabled={length < MIN_DESCRIPTION_CHARS}
          pending={props.saving}
          pendingText="Saving…"
        >
          {props.submitLabel}
        </Button>
        {props.onCancel && (
          <Button type="button" variant="ghost" onClick={props.onCancel}>
            Cancel
          </Button>
        )}
      </div>
    </form>
  )
}
