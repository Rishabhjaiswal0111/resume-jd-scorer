import { CheckCircle2, FlaskConical, Wand2, XCircle } from 'lucide-react'
import { useId, useState, type FormEvent } from 'react'

import { Button } from '@/components/ui/button'
import { Field } from '@/components/ui/field'
import { Input, Textarea } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { formatDaysAgo, formatDuration } from '@/lib/format'

import {
  BLANK_COMPANY,
  errorText,
  SOURCE_LABELS,
  useDetect,
  useTestCompany,
  type CompanyFields,
  type TestResult,
} from './companies-api'
import { OUTSIDE } from './parts'

type Identifier = 'board' | 'tenant' | 'pod' | 'site' | 'host'

/** What each source needs, with where to find it in the careers-page address. */
const NEEDS: Record<string, { field: Identifier; label: string; hint: string }[]> = {
  greenhouse: [{ field: 'board', label: 'Board name', hint: 'job-boards.greenhouse.io/<board>' }],
  lever: [
    { field: 'board', label: 'Site name', hint: 'jobs.lever.co/<site>' },
    { field: 'host', label: 'API host (EU only)', hint: 'api.eu.lever.co for jobs.eu.lever.co' },
  ],
  ashby: [{ field: 'board', label: 'Board name', hint: 'jobs.ashbyhq.com/<board>' }],
  smartrecruiters: [
    { field: 'board', label: 'Company id', hint: 'careers.smartrecruiters.com/<id>' },
  ],
  workday: [
    { field: 'tenant', label: 'Tenant', hint: '<tenant>.wd5.myworkdayjobs.com' },
    { field: 'pod', label: 'Pod', hint: 'wd1, wd3, wd5, wd12 … in the address' },
    { field: 'site', label: 'Site', hint: '…myworkdayjobs.com/<site>' },
  ],
  oracle: [
    { field: 'host', label: 'Host', hint: '<name>.fa.oraclecloud.com' },
    { field: 'site', label: 'Site number', hint: '…/sites/<CX_1001>/…' },
  ],
  amazon: [],
  successfactors: [{ field: 'host', label: 'Careers site host', hint: 'careers.example.com' }],
}

export function TestOutcome(props: { result: TestResult; maxAgeDays: number }) {
  const r = props.result
  if (!r.ok)
    return (
      <div role="alert" className="flex gap-2 rounded-lg bg-destructive/10 p-3 text-sm">
        <XCircle className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />
        <div>
          <p className="font-medium">Couldn’t read this careers site</p>
          <p className="text-muted-foreground">
            {errorText(r.error_code)} ({formatDuration(r.duration_ms)}, {r.requests}{' '}
            {r.requests === 1 ? 'request' : 'requests'})
          </p>
        </div>
      </div>
    )
  return (
    <div className="space-y-2 rounded-lg bg-score-strong/10 p-3 text-sm">
      <p className="flex items-center gap-2 font-medium">
        <CheckCircle2 className="size-4 text-score-strong" aria-hidden />
        Read it: {r.found} {r.found === 1 ? 'opening' : 'openings'} in India from the last{' '}
        {props.maxAgeDays} days
        {!r.complete && ' (the newest ones)'}
      </p>
      <p className="text-muted-foreground">
        Took {formatDuration(r.duration_ms)}, {r.requests}{' '}
        {r.requests === 1 ? 'request' : 'requests'}.
        {r.found === 0 && ' The site works but has nothing recent in India right now.'}
      </p>
      {r.sample.length > 0 && (
        <ul className="space-y-1">
          {r.sample.map((s) => (
            <li key={s.url} className="truncate">
              <a href={s.url} {...OUTSIDE} className="text-primary hover:underline">
                {s.title}
              </a>{' '}
              <span className="text-muted-foreground">
                · {s.location} · {formatDaysAgo(s.posted_at)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/**
 * Add or edit a company: paste its careers-page address to fill in the source, check the
 * details, Test (reads the live site, saves nothing), then Save.
 */
export function CompanyForm(props: {
  initial: CompanyFields
  sectors: string[]
  maxAgeDays: number
  submitLabel: string
  saving: boolean
  error: string | null
  onSubmit: (fields: CompanyFields) => void
  onCancel?: () => void
  /** New companies start from a pasted address. */
  withDetect?: boolean
}) {
  const id = useId()
  const [f, setF] = useState<CompanyFields>(props.initial)
  const [url, setUrl] = useState('')
  const detect = useDetect()
  const test = useTestCompany()
  const needs = NEEDS[f.source] ?? []

  function set<K extends keyof CompanyFields>(key: K, value: CompanyFields[K]) {
    setF((prev) => ({ ...prev, [key]: value }))
    test.reset()
  }

  function fillFromUrl(event: FormEvent) {
    event.preventDefault()
    if (!url.trim()) return
    detect.mutate(url, {
      onSuccess: (d) =>
        setF((prev) => ({
          ...BLANK_COMPANY,
          ...d.fields,
          name: prev.name,
          sector: prev.sector,
          enabled: prev.enabled,
          careers_url: url.trim().startsWith('http') ? url.trim() : `https://${url.trim()}`,
        })),
    })
    test.reset()
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    props.onSubmit(f)
  }

  const keywords = (f.keywords ?? []).join(', ')
  return (
    <div className="space-y-6">
      {props.withDetect && (
        <form onSubmit={fillFromUrl} className="space-y-2">
          <Field
            id={`${id}-url`}
            label="Careers page address"
            hint="Paste the page that lists the company’s jobs, e.g. jobs.lever.co/acme or acme.wd5.myworkdayjobs.com/Careers"
          >
            <div className="flex gap-2">
              <Input
                id={`${id}-url`}
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="https://…"
                className="min-w-0 flex-1"
              />
              <Button
                type="submit"
                variant="outline"
                disabled={!url.trim()}
                pending={detect.isPending}
                pendingText="Reading…"
              >
                <Wand2 aria-hidden />
                Fill in
              </Button>
            </div>
          </Field>
          {detect.isError && (
            <p role="alert" className="text-sm text-destructive">
              {detect.error.message}
            </p>
          )}
          {detect.data && (
            <p className="text-sm text-muted-foreground" aria-live="polite">
              {detect.data.existing
                ? `Already in the list as “${detect.data.existing}”.`
                : `Recognised as ${SOURCE_LABELS[detect.data.source] ?? detect.data.source}.`}{' '}
              {detect.data.note}
            </p>
          )}
        </form>
      )}

      <form onSubmit={submit} className="space-y-5">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field id={`${id}-name`} label="Company name">
            <Input
              id={`${id}-name`}
              required
              maxLength={120}
              value={f.name}
              onChange={(e) => set('name', e.target.value)}
            />
          </Field>
          <Field id={`${id}-sector`} label="Sector" hint="Pick one or type a new one">
            <Input
              id={`${id}-sector`}
              required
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
          <Field id={`${id}-source`} label="Careers site runs on">
            <Select
              id={`${id}-source`}
              value={f.source}
              onChange={(e) => set('source', e.target.value)}
              className="w-full"
            >
              {Object.entries(SOURCE_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          {needs.map((n) => (
            <Field key={n.field} id={`${id}-${n.field}`} label={n.label} hint={n.hint}>
              <Input
                id={`${id}-${n.field}`}
                value={f[n.field] ?? ''}
                onChange={(e) => set(n.field, e.target.value || null)}
                className="font-mono text-sm"
              />
            </Field>
          ))}
          {f.source === 'successfactors' && (
            <Field
              id={`${id}-keywords`}
              label="Search words"
              hint="Comma separated. Its feed shows the newest 20 per word, so big employers need a few (India, Analyst, Consulting)."
            >
              <Input
                id={`${id}-keywords`}
                value={keywords}
                onChange={(e) => {
                  const words = e.target.value.split(',').map((k) => k.trim())
                  set('keywords', words.some(Boolean) ? words.filter(Boolean) : [''])
                }}
              />
            </Field>
          )}
          <Field
            id={`${id}-max`}
            label="Most openings per sync"
            hint="Leave empty for the default (100)"
          >
            <Input
              id={`${id}-max`}
              type="number"
              min={1}
              max={1000}
              value={f.max_openings ?? ''}
              onChange={(e) => set('max_openings', e.target.value ? Number(e.target.value) : null)}
            />
          </Field>
          {f.source === 'workday' && (
            <Field
              id={`${id}-pages`}
              label="Pages to read"
              hint="20 openings a page; default 15. More for very large employers."
            >
              <Input
                id={`${id}-pages`}
                type="number"
                min={1}
                max={50}
                value={f.max_pages ?? ''}
                onChange={(e) => set('max_pages', e.target.value ? Number(e.target.value) : null)}
              />
            </Field>
          )}
          <Field
            id={`${id}-careers`}
            label="Careers page link (shown)"
            hint="Leave empty to use the one made from the details above"
          >
            <Input
              id={`${id}-careers`}
              type="url"
              value={f.careers_url ?? ''}
              onChange={(e) => set('careers_url', e.target.value || null)}
            />
          </Field>
        </div>

        <div className="space-y-2">
          {f.source === 'successfactors' && (
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="size-4 accent-primary"
                checked={f.assume_region}
                onChange={(e) => set('assume_region', e.target.checked)}
              />
              Every opening on this site is in India (its feed never names the country)
            </label>
          )}
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="size-4 accent-primary"
              checked={f.enabled}
              onChange={(e) => set('enabled', e.target.checked)}
            />
            Gather openings from this company
          </label>
        </div>

        <Field id={`${id}-notes`} label="Notes (optional)">
          <Textarea
            id={`${id}-notes`}
            rows={2}
            maxLength={1000}
            value={f.notes ?? ''}
            onChange={(e) => set('notes', e.target.value || null)}
          />
        </Field>

        {test.data && <TestOutcome result={test.data} maxAgeDays={props.maxAgeDays} />}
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
            pending={test.isPending}
            pendingText="Reading the site…"
            onClick={() =>
              test.mutate({ ...f, name: f.name || 'Test', sector: f.sector || 'Test' })
            }
          >
            <FlaskConical aria-hidden />
            Test
          </Button>
          <Button type="submit" pending={props.saving} pendingText="Saving…">
            {props.submitLabel}
          </Button>
          {props.onCancel && (
            <Button type="button" variant="ghost" onClick={props.onCancel}>
              Cancel
            </Button>
          )}
          <span className="text-xs text-muted-foreground">
            Test reads the live careers site and saves nothing.
          </span>
        </div>
      </form>
    </div>
  )
}
