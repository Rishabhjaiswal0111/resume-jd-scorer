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
      <span className="hidden min-w-0 text-sm text-muted-foreground sm:block">
        <span className="truncate">{me.data.name}</span>
      </span>
      {me.data.is_demo && (
        <Badge tone="accent" className="hidden sm:inline-flex">
          Demo
        </Badge>
      )}
      {ROLE_LABEL[me.data.role] && (
        <Badge tone="outline" className="hidden sm:inline-flex">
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
  return (
    <div className="flex min-h-screen flex-col">
      {/* New pages open at the top; Back returns to where you were on the page. */}
      <ScrollRestoration />
      <header className="sticky top-0 z-10 border-b bg-background/85 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-2 px-4 sm:gap-6">
          <NavLink to={home} aria-label="Home" className="shrink-0">
            <span className="hidden sm:inline">
              <Logo />
            </span>
            <span className="sm:hidden">
              <Logo showName={false} />
            </span>
          </NavLink>
          <nav className="flex min-w-0 [scrollbar-width:none] gap-0.5 overflow-x-auto text-sm whitespace-nowrap sm:gap-1">
            {NAV[area].map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  cn(
                    'rounded-md px-1.5 py-1 text-muted-foreground transition-colors hover:text-foreground sm:px-2',
                    isActive &&
                      'bg-accent font-medium text-accent-foreground hover:text-accent-foreground',
                  )
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex shrink-0 items-center gap-2">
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
