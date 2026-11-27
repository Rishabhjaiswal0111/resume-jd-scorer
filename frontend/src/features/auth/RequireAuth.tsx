import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router'

import { Skeleton } from '@/components/ui/skeleton'

import { homeFor, isStaff, useMe } from './api'

/**
 * Renders children only for a signed-in user; otherwise goes to /login and back after.
 * `area` keeps each kind of account on its own pages: the hiring team's (staff) or a
 * candidate's. The API refuses the other area anyway (403); this only avoids showing it.
 */
export function RequireAuth({
  children,
  area,
}: {
  children: ReactNode
  area: 'staff' | 'candidate'
}) {
  const me = useMe()
  const location = useLocation()
  if (me.isPending) {
    return (
      <div className="mx-auto max-w-6xl space-y-3 p-6" aria-busy="true">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-32" />
      </div>
    )
  }
  if (me.isError) {
    return (
      <p role="alert" className="p-6 text-sm text-destructive">
        Couldn&apos;t reach the server: {me.error.message}
      </p>
    )
  }
  if (!me.data) {
    const next = encodeURIComponent(location.pathname + location.search)
    return <Navigate to={`/login?next=${next}`} replace />
  }
  if ((area === 'staff') !== isStaff(me.data)) return <Navigate to={homeFor(me.data)} replace />
  return children
}

/** "/": each account's own start page. */
export function HomeRedirect() {
  const me = useMe()
  if (me.isPending) return null
  return <Navigate to={me.data ? homeFor(me.data) : '/login'} replace />
}
