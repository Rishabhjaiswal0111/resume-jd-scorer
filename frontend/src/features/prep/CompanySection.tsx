import { ExternalLink } from 'lucide-react'
import type { ReactNode } from 'react'

import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'

import type { CompanyFigure, CompanyProfile, PackContent } from './api'
import { formatCount, formatMoney } from './format'
import { EXTERNAL, NewsList } from './items'

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm font-medium break-words">{children}</dd>
    </div>
  )
}

function AsOf({ figure }: { figure: CompanyFigure }) {
  return figure.as_of ? (
    <span className="font-normal text-muted-foreground"> (as of {figure.as_of})</span>
  ) : null
}

function money(figure: CompanyFigure) {
  return (
    <>
      {formatMoney(Number(figure.amount), figure.currency)}
      <AsOf figure={figure} />
    </>
  )
}

function Facts({ profile }: { profile: CompanyProfile }) {
  const facts: [string, ReactNode][] = []
  if (profile.industry) facts.push(['Industry', profile.industry])
  if (profile.founded_year) facts.push(['Founded', profile.founded_year])
  if (profile.headquarters) facts.push(['Headquarters', profile.headquarters])
  if (profile.ceo) facts.push(['CEO', profile.ceo])
  if (profile.employees)
    facts.push([
      'Employees',
      <>
        {formatCount(Number(profile.employees.amount))}
        <AsOf figure={profile.employees} />
      </>,
    ])
  if (profile.revenue) facts.push(['Revenue', money(profile.revenue)])
  if (profile.net_income) facts.push(['Net income', money(profile.net_income)])
  if (profile.ticker || profile.stock_exchange)
    facts.push(['Stock', [profile.ticker, profile.stock_exchange].filter(Boolean).join(' · ')])
  if (profile.website)
    facts.push([
      'Website',
      <a href={profile.website} {...EXTERNAL} className="text-primary hover:underline">
        {profile.website.replace(/^https?:\/\/(www\.)?/, '').replace(/\/$/, '')}
      </a>,
    ])
  if (!facts.length) return null
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3 lg:grid-cols-4">
      {facts.map(([label, value]) => (
        <Fact key={label} label={label}>
          {value}
        </Fact>
      ))}
    </dl>
  )
}

/** "About the company": what it does, key facts and finances, and its recent key results.
 *  `onHide` / `onShow` are the recruiter's controls ("that's the wrong company"). */
export function CompanySection({
  pack,
  onHide,
  onShow,
}: {
  pack: PackContent
  onHide?: () => void
  onShow?: () => void
}) {
  const profile = pack.company_profile
  if (!profile && !pack.company_updates.length && !(pack.company_profile_hidden && onShow))
    return null
  const name = profile?.name ?? pack.company ?? 'the company'
  return (
    <Card data-track-section="company">
      <CardHeader>
        <CardTitle>About {name}</CardTitle>
        <CardDescription>
          {profile?.description
            ? `${profile.description.charAt(0).toUpperCase()}${profile.description.slice(1)}.`
            : 'Worth knowing before the interview.'}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        {profile && (
          <section className="space-y-4">
            {profile.summary && <p className="text-sm leading-relaxed">{profile.summary}</p>}
            <Facts profile={profile} />
            <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
              <span>
                Source:{' '}
                {profile.wikipedia_url && (
                  <>
                    <a href={profile.wikipedia_url} {...EXTERNAL} className="underline">
                      Wikipedia
                    </a>{' '}
                    (CC BY-SA) ·{' '}
                  </>
                )}
                <a href={profile.wikidata_url} {...EXTERNAL} className="underline">
                  Wikidata
                </a>
                . Figures can be out of date: check the year.
              </span>
              {onHide && (
                <Button
                  size="sm"
                  variant="ghost"
                  className="h-auto px-1 py-0 text-xs"
                  onClick={onHide}
                >
                  Not this company? Hide
                </Button>
              )}
            </p>
          </section>
        )}
        {!profile && pack.company_profile_hidden && onShow && (
          <p className="text-sm text-muted-foreground">
            You hid the company profile as the wrong company.{' '}
            <Button size="sm" variant="ghost" className="h-auto px-1 py-0" onClick={onShow}>
              Show it again
            </Button>
          </p>
        )}
        {pack.company_updates.map((theme) => (
          <section
            key={theme.topic}
            className="space-y-3"
            data-track-section="updates"
            data-track-topic={theme.topic}
          >
            <h4 className="flex items-center gap-1.5 text-xs font-medium tracking-wide text-muted-foreground uppercase">
              <ExternalLink className="size-3.5" aria-hidden />
              {theme.topic}
            </h4>
            <NewsList items={theme.news} />
          </section>
        ))}
      </CardContent>
    </Card>
  )
}
