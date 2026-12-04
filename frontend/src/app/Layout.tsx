import { LogOut } from 'lucide-react'
import { NavLink, Outlet, ScrollRestoration, useNavigate } from 'react-router'

import { Logo } from '@/components/brand/logo'
import { ScoreDisplayToggle } from '@/components/score/score-display-toggle'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useLogout, useMe } from '@/features/auth/api'
import { HealthBadge } from '@/features/health/HealthBadge'
import { cn } from '@/lib/utils'

import { ErrorBoundary } from './ErrorBoundary'

const NAV: Record<'staff' | 'candidate', { to: string; label: string }[]> = {
  staff: [
    { to: '/jobs', label: 'Jobs' },
    { to: '/openings', label: 'Openings' },
    { to: '/search', label: 'Search' },
    { to: '/analytics', label: 'Analytics' },
  ],
  candidate: [{ to: '/my/jobs', label: 'Jobs' }],
}

const ROLE_LABEL: Record<string, string> = { admin: 'Admin', candidate: 'Candidate' }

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
  const home = area === 'staff' ? '/jobs' : '/my/jobs'
  // A single link fits next to the logo on a phone; several wrap onto their own row
  // below md, evenly spread, so none is hidden off the edge.
  const ownRow = NAV[area].length > 1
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
              'flex gap-1 text-sm whitespace-nowrap',
              ownRow && 'order-last basis-full pb-2 md:order-none md:basis-auto md:pb-0',
            )}
          >
            {NAV[area].map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  cn(
                    'flex-1 rounded-md px-2 py-1.5 text-center text-muted-foreground transition-colors hover:text-foreground md:flex-none md:py-1',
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
          <Outlet />
        </ErrorBoundary>
      </main>
    </div>
  )
}
