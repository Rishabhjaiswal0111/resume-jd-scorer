import { LogOut } from 'lucide-react'
import { NavLink, Outlet, ScrollRestoration, useNavigate } from 'react-router'

import { Logo } from '@/components/brand/logo'
import { ScoreDisplayToggle } from '@/components/score/score-display-toggle'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useLogout, useMe, type User } from '@/features/auth/api'
import { HealthBadge } from '@/features/health/HealthBadge'
import { cn } from '@/lib/utils'

import { VerifyEmailCard } from '@/pages/VerifyEmailCard'

import { ErrorBoundary } from './ErrorBoundary'

const NAV: Record<'staff' | 'candidate', { to: string; label: string }[]> = {
  staff: [
    { to: '/jobs', label: 'Jobs' },
    { to: '/openings', label: 'Openings' },
    { to: '/search', label: 'Search' },
    { to: '/analytics', label: 'Analytics' },
  ],
  candidate: [
    { to: '/my/jobs', label: 'Jobs' },
    { to: '/my/plan', label: 'Plan' },
  ],
}

const ROLE_LABEL: Record<string, string> = {
  admin: 'Platform admin',
  org_admin: 'Admin',
  candidate: 'Candidate',
}

/** The nav for this account: the institute page for an institute's team, the console
 * for the platform admin. */
function navFor(area: 'staff' | 'candidate', user: User | null | undefined) {
  if (area === 'candidate' || !user) return NAV[area]
  const items = [...NAV.staff]
  if (user.organization) items.push({ to: '/institute', label: 'Institute' })
  if (user.role === 'admin') items.push({ to: '/admin', label: 'Admin' })
  return items
}

function UserMenu() {
  const me = useMe()
  const logout = useLogout()
  const navigate = useNavigate()
  if (!me.data) return null
  return (
    <div className="flex items-center gap-2">
      <span className="hidden min-w-0 text-sm text-muted-foreground lg:block">
        <span className="truncate">{me.data.name}</span>
      </span>
      {me.data.is_demo && (
        <Badge tone="accent" className="hidden lg:inline-flex">
          Demo
        </Badge>
      )}
      {ROLE_LABEL[me.data.role] && (
        <Badge tone="outline" className="hidden lg:inline-flex">
          {ROLE_LABEL[me.data.role]}
        </Badge>
      )}
      <Button
        variant="ghost"
        size="icon"
        aria-label="Sign out"
        title="Sign out"
        disabled={logout.isPending}
        onClick={() =>
          logout.mutate(undefined, { onSettled: () => navigate('/login', { replace: true }) })
        }
      >
        <LogOut aria-hidden />
      </Button>
    </div>
  )
}

export function Layout({ area }: { area: 'staff' | 'candidate' }) {
  const me = useMe()
  const home = area === 'staff' ? '/jobs' : '/my/jobs'
  const nav = navFor(area, me.data)
  // A single link fits next to the logo on a phone; several wrap onto their own row
  // below md, evenly spread, so none is hidden off the edge.
  const ownRow = nav.length > 1
  return (
    <div className="flex min-h-screen flex-col">
      {/* New pages open at the top; Back returns to where you were on the page. */}
      <ScrollRestoration />
      <header className="sticky top-0 z-10 border-b bg-background/85 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-3 px-4 md:h-14 md:flex-nowrap md:gap-x-6">
          <NavLink to={home} aria-label="Home" className="flex h-14 shrink-0 items-center">
            <span className="hidden md:inline">
              <Logo />
            </span>
            <span className="md:hidden">
              <Logo showName={false} />
            </span>
          </NavLink>
          <nav
            aria-label="Main"
            className={cn(
              // Many links on a phone: the row scrolls sideways, the page never does.
              'flex min-w-0 [scrollbar-width:none] gap-0.5 overflow-x-auto text-sm whitespace-nowrap sm:gap-1',
              ownRow && 'order-last basis-full pb-2 md:order-none md:basis-auto md:pb-0',
            )}
          >
            {nav.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  cn(
                    'flex-1 shrink-0 rounded-md px-1.5 py-1.5 text-center text-muted-foreground transition-colors hover:text-foreground sm:px-2 md:flex-none md:py-1',
                    isActive &&
                      'bg-accent font-medium text-accent-foreground hover:text-accent-foreground',
                  )
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex h-14 shrink-0 items-center gap-2">
            <HealthBadge />
            {area === 'staff' && <ScoreDisplayToggle />}
            <UserMenu />
          </div>
        </div>
      </header>
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:py-8">
        {/* Per-page boundary: a crash in one page keeps the header usable. */}
        <ErrorBoundary>
          {area === 'candidate' && me.data && !me.data.email_verified && (
            <div className="mb-6">
              <VerifyEmailCard />
            </div>
          )}
          <Outlet />
        </ErrorBoundary>
      </main>
    </div>
  )
}
