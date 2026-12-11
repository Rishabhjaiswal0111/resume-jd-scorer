import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'

import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { useMe, type User } from '@/features/auth/api'
import { apiFetch } from '@/lib/api/client'
import { queryKeys } from '@/lib/api/query-keys'
import type { components } from '@/lib/api/schema'

type CodeSent = components['schemas']['CodeSent']

/** Confirm the email with the 6-digit code: starts the trial (docs/adr/0018). */
export function VerifyEmailCard() {
  const me = useMe()
  const queryClient = useQueryClient()
  const [code, setCode] = useState('')
  // Dev only (console email backend): the code, so a local sign-up can go on.
  const [hint, setHint] = useState<string | null>(me.data?.dev_code ?? null)
  const verify = useMutation({
    mutationFn: (value: string) =>
      apiFetch<User>('/auth/verify', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ code: value }),
      }),
    onSuccess: (user) => {
      queryClient.setQueryData(queryKeys.me, user)
      void queryClient.invalidateQueries({ queryKey: ['me'] })
    },
  })
  const resend = useMutation({
    mutationFn: () => apiFetch<CodeSent>('/auth/verify/send', { method: 'POST' }),
    onSuccess: (sent) => setHint(sent.dev_code ?? null),
  })
  if (!me.data || me.data.email_verified) return null

  function submit(event: FormEvent) {
    event.preventDefault()
    verify.mutate(code.trim())
  }

  return (
    <Card>
      <CardContent className="space-y-3 pt-4">
        <p className="text-sm">
          Enter the code we sent to <span className="font-medium">{me.data.email}</span> to start
          your free week.
        </p>
        <form onSubmit={submit} className="flex flex-wrap gap-2">
          <Input
            aria-label="Code"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={8}
            className="w-32"
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
          <Button
            type="submit"
            pending={verify.isPending}
            pendingText="Checking…"
            disabled={code.trim().length < 4}
          >
            Confirm
          </Button>
          <Button
            type="button"
            variant="ghost"
            pending={resend.isPending}
            pendingText="Sending…"
            onClick={() => resend.mutate()}
          >
            Send again
          </Button>
        </form>
        {hint && <p className="text-xs text-muted-foreground">Dev code: {hint}</p>}
        {(verify.error ?? resend.error) && (
          <p role="alert" className="text-sm text-destructive">
            {(verify.error ?? resend.error)?.message}
          </p>
        )}
      </CardContent>
    </Card>
  )
}
