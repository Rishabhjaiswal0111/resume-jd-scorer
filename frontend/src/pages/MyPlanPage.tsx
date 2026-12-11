import { useQuery } from '@tanstack/react-query'
import { Check, Copy } from 'lucide-react'
import { useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { PageHeader } from '@/components/ui/page-header'
import { Skeleton } from '@/components/ui/skeleton'
import { useMyPlan } from '@/features/plans/api'
import { MeterBar } from '@/features/plans/parts'
import { apiFetch } from '@/lib/api/client'
import type { components } from '@/lib/api/schema'
import { formatDate } from '@/lib/format'

import { VerifyEmailCard } from './VerifyEmailCard'

type Offer = components['schemas']['PlanOffer']

const rupees = (paise: number) => `₹${Math.round(paise / 100).toLocaleString('en-IN')}`

function offerLines(o: Offer): string[] {
  const l = o.limits
  return [
    `${l.job_added ?? '∞'} jobs a month`,
    `${l.open_search ?? '∞'} Open Search searches`,
    o.features.feed_all_companies
      ? 'Every company, as soon as posted'
      : '10 companies, a day later',
    o.features.prep_videos ? 'Prep with videos' : 'Company profile and news',
    o.features.practice_all ? 'All practice questions and notes' : 'Top 3 practice questions',
  ]
}

function InviteLink({ code }: { code: string }) {
  const [copied, setCopied] = useState(false)
  const link = `${window.location.origin}/signup?ref=${code}`
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span className="min-w-0 truncate font-mono text-xs">{link}</span>
      <Button
        size="sm"
        variant="outline"
        onClick={() => {
          void navigator.clipboard?.writeText(link)
          setCopied(true)
        }}
      >
        {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
        {copied ? 'Copied' : 'Copy'}
      </Button>
    </div>
  )
}

/** A student's plan: what's left, what's included, the plans, an invite link. */
export function MyPlanPage() {
  const plan = useMyPlan()
  const offers = useQuery({
    queryKey: ['me', 'plans'],
    queryFn: () => apiFetch<Offer[]>('/me/plans'),
    enabled: Boolean(plan.data && !plan.data.institute),
  })
  if (plan.isPending) return <Skeleton className="h-64" />
  if (plan.isError)
    return (
      <p role="alert" className="text-sm text-destructive">
        {plan.error.message}
      </p>
    )
  const p = plan.data
  return (
    <div className="space-y-6">
      <PageHeader title="Your plan" />
      {!p.email_verified && <VerifyEmailCard />}
      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2 text-base">
            {p.institute ? `${p.institute} · ${p.plan}` : p.plan}
            {p.status !== 'active' && <Badge tone="medium">{p.status}</Badge>}
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4 pb-5">
          {p.trial_ends_at && p.status === 'trial' && (
            <p className="text-sm text-muted-foreground">
              Trial ends {formatDate(p.trial_ends_at)}
            </p>
          )}
          {p.status_reason && p.status !== 'active' && p.status !== 'trial' && (
            <p className="text-sm text-muted-foreground">{p.status_reason}</p>
          )}
          {p.meters.map((m) => (
            <MeterBar key={m.meter} meter={m} />
          ))}
          {p.period_end && (
            <p className="text-xs text-muted-foreground">Resets {formatDate(p.period_end)}</p>
          )}
        </CardContent>
      </Card>
      {offers.data && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          {offers.data.map((o) => (
            <Card key={o.code} className={o.current ? 'border-primary' : undefined}>
              <CardHeader>
                <CardTitle className="flex items-center justify-between text-base">
                  {o.name}
                  {o.current && <Badge tone="accent">Yours</Badge>}
                </CardTitle>
                <p className="text-2xl font-semibold">
                  {o.price_paise ? rupees(o.price_paise) : '₹0'}
                  <span className="text-sm font-normal text-muted-foreground"> / month</span>
                </p>
              </CardHeader>
              <CardContent className="pb-5">
                <ul className="space-y-1.5 text-sm">
                  {offerLines(o).map((line) => (
                    <li key={line} className="flex gap-2">
                      <Check className="mt-0.5 size-4 shrink-0 text-score-strong" aria-hidden />
                      {line}
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
      {offers.data && (
        <p className="text-sm text-muted-foreground">
          Paying online is coming soon. Until then, our team switches plans on for you.
        </p>
      )}
      {p.referral_code && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              Invite a classmate: you both get 2 more jobs
            </CardTitle>
          </CardHeader>
          <CardContent className="pb-5">
            <InviteLink code={p.referral_code} />
          </CardContent>
        </Card>
      )}
    </div>
  )
}
