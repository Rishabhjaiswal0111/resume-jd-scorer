import { Pencil, Plus, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'

import { BackLink } from '@/components/ui/back-link'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Input } from '@/components/ui/input'
import { PageHeader } from '@/components/ui/page-header'
import { Skeleton } from '@/components/ui/skeleton'
import { useTeamAnalytics } from '@/features/analytics/api'
import { useAddProgram, useDeleteProgram, usePrograms, useRenameProgram } from '@/lib/programs'

/** The programmes candidates pick at sign-up: add, rename, or remove an empty one. */
export function ProgramsPage() {
  const programs = usePrograms()
  const counts = useTeamAnalytics()
  const add = useAddProgram()
  const rename = useRenameProgram()
  const remove = useDeleteProgram()
  const [name, setName] = useState('')
  const [editing, setEditing] = useState<{ id: string; name: string } | null>(null)
  const students = new Map(
    (counts.data?.programs ?? []).map((p) => [p.program_id ?? 'none', p.students]),
  )
  const error = add.error ?? rename.error ?? remove.error

  function submit(event: FormEvent) {
    event.preventDefault()
    if (name.trim()) add.mutate(name.trim(), { onSuccess: () => setName('') })
  }
  function saveRename(event: FormEvent) {
    event.preventDefault()
    if (editing?.name.trim())
      rename.mutate(
        { id: editing.id, name: editing.name.trim() },
        { onSuccess: () => setEditing(null) },
      )
  }

  return (
    <div className="space-y-6">
      <BackLink fallback={{ to: '/analytics?view=programs', label: 'Analytics' }} />
      <PageHeader title="Programmes" />
      <form onSubmit={submit} className="flex gap-2">
        <Input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="e.g. MBA 2027 · Marketing"
          aria-label="New programme"
          maxLength={120}
        />
        <Button type="submit" pending={add.isPending} disabled={!name.trim()}>
          <Plus aria-hidden />
          Add
        </Button>
      </form>
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error.message}
        </p>
      )}
      {programs.isPending && <Skeleton className="h-40" />}
      {programs.data?.length === 0 && (
        <EmptyState title="No programmes yet" description="Candidates pick one when signing up." />
      )}
      {programs.data && programs.data.length > 0 && (
        <Card>
          <ul className="divide-y">
            {programs.data.map((p) => {
              const n = students.get(p.id) ?? 0
              return (
                <li key={p.id} className="flex items-center gap-3 px-4 py-2.5 text-sm">
                  {editing?.id === p.id ? (
                    <form onSubmit={saveRename} className="flex flex-1 gap-2">
                      <Input
                        autoFocus
                        aria-label="Programme name"
                        value={editing.name}
                        maxLength={120}
                        onChange={(e) => setEditing({ id: p.id, name: e.target.value })}
                      />
                      <Button type="submit" size="sm" pending={rename.isPending}>
                        Save
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        onClick={() => setEditing(null)}
                      >
                        Cancel
                      </Button>
                    </form>
                  ) : (
                    <>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate font-medium">{p.name}</span>
                        <span className="block text-xs text-muted-foreground">
                          {n} student{n === 1 ? '' : 's'}
                        </span>
                      </span>
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={`Rename ${p.name}`}
                        onClick={() => setEditing({ id: p.id, name: p.name })}
                      >
                        <Pencil aria-hidden />
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={`Remove ${p.name}`}
                        disabled={n > 0 || remove.isPending}
                        title={n > 0 ? 'Students belong to it' : undefined}
                        onClick={() => remove.mutate(p.id)}
                      >
                        <Trash2 aria-hidden />
                      </Button>
                    </>
                  )}
                </li>
              )
            })}
          </ul>
        </Card>
      )}
    </div>
  )
}
