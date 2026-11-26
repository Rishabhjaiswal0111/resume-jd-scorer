import { Newspaper, PlayCircle } from 'lucide-react'

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'

import { hasContent, type PackContent } from './api'
import { CompanySection } from './CompanySection'
import { NewsList, VideoGrid } from './items'

function SubHeading({ icon: Icon, children }: { icon: typeof Newspaper; children: string }) {
  return (
    <h4 className="flex items-center gap-1.5 text-xs font-medium tracking-wide text-muted-foreground uppercase">
      <Icon className="size-3.5" aria-hidden />
      {children}
    </h4>
  )
}

/** The material itself: company news, role videos, then each key skill's videos and news.
 *  Shared by the recruiter's job page and (Phase 2) the candidate portal. */
export function PrepPackView({
  pack,
  roleTitle,
  onHideProfile,
  onShowProfile,
}: {
  pack: PackContent
  roleTitle: string
  /** Recruiter only: mark the matched company profile as the wrong company (or undo). */
  onHideProfile?: () => void
  onShowProfile?: () => void
}) {
  if (!hasContent(pack))
    return (
      <EmptyState
        title="Nothing found yet"
        description="No videos or recent news matched this role's key skills or company."
      />
    )
  return (
    <div className="space-y-6">
      <CompanySection pack={pack} onHide={onHideProfile} onShow={onShowProfile} />
      {pack.role_videos.length > 0 && (
        <Card data-track-section="role">
          <CardHeader>
            <CardTitle>{roleTitle} interviews</CardTitle>
            <CardDescription>Questions often asked for this kind of role.</CardDescription>
          </CardHeader>
          <CardContent>
            <VideoGrid videos={pack.role_videos} />
          </CardContent>
        </Card>
      )}
      {pack.topics.map((topic) => (
        <Card key={topic.topic} data-track-section="skill" data-track-topic={topic.topic}>
          <CardHeader>
            <CardTitle>{topic.topic}</CardTitle>
            <CardDescription>A key skill for this role.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
            {topic.videos.length > 0 && (
              <section className="space-y-3">
                <SubHeading icon={PlayCircle}>Interview questions</SubHeading>
                <VideoGrid videos={topic.videos} />
              </section>
            )}
            {topic.news.length > 0 && (
              <section className="space-y-3">
                <SubHeading icon={Newspaper}>In the news</SubHeading>
                <NewsList items={topic.news} />
              </section>
            )}
          </CardContent>
        </Card>
      ))}
    </div>
  )
}
