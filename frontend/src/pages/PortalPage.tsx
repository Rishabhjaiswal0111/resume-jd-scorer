import { useEffect } from 'react'
import { useParams } from 'react-router'

import { Logo } from '@/components/brand/logo'
import { EmptyState } from '@/components/ui/empty-state'
import { Skeleton } from '@/components/ui/skeleton'
import { linkPortal, usePortal } from '@/features/portal/api'
import { PortalContent } from './PortalContent'
import { isNotFound } from '@/lib/api/client'

/** Keep a private link out of search engines. */
function useNoIndex() {
  useEffect(() => {
    const meta = document.createElement('meta')
    meta.name = 'robots'
    meta.content = 'noindex, nofollow'
    document.head.appendChild(meta)
    return () => meta.remove()
  }, [])
}

/**
 * The candidate's interview-prep page, opened from the link the recruiter sent. Shows the
 * job's material (no scores or recruiter details) and records activity for the recruiter,
 * which the page says plainly.
 */
export function PortalPage() {
  const { token = '' } = useParams()
  const base = linkPortal(token)
  const portal = usePortal(base, Boolean(token))
  useNoIndex()

  const title = portal.data?.job_title
  useEffect(() => {
    if (title) document.title = `Interview prep · ${title}`
  }, [title])

  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b bg-background">
        <div className="mx-auto flex h-14 max-w-5xl items-center px-4">
          <Logo />
        </div>
      </header>
      <main className="mx-auto w-full max-w-5xl flex-1 space-y-6 px-4 py-6 sm:py-8">
        {portal.isPending && (
          <div className="space-y-4">
            <Skeleton className="h-10 w-2/3" />
            <Skeleton className="h-64" />
          </div>
        )}
        {portal.isError && (
          <EmptyState
            title={isNotFound(portal.error) ? 'This link isn’t valid any more' : 'Couldn’t load'}
            description={
              isNotFound(portal.error)
                ? 'Ask the recruiter who sent it for a new link.'
                : portal.error.message
            }
          />
        )}
        {portal.data && <PortalContent base={base} view={portal.data} />}
      </main>
    </div>
  )
}
