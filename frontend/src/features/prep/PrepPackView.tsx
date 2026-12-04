import { Newspaper, PlayCircle } from 'lucide-react'

import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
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

/** "consumer insights" -> "Consumer insights"; "SQL", "iOS" stay as they are. */
function sentenceCase(text: string): string {
  return /^[a-z]/.test(text) && !/[A-Z]/.test(text)
    ? text.charAt(0).toUpperCase() + text.slice(1)
    : text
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
        description="No videos or news matched this role yet."
      />
    )
  return (
    <div className="space-y-6">
      <CompanySection pack={pack} onHide={onHideProfile} onShow={onShowProfile} />
      {pack.role_videos.length > 0 && (
        <Card data-track-section="role">
          <CardHeader>
            <CardTitle>{roleTitle} interviews</CardTitle>
          </CardHeader>
          <CardContent>
            <VideoGrid videos={pack.role_videos} />
          </CardContent>
        </Card>
      )}
      {pack.topics.map((topic) => (
        <Card key={topic.topic} data-track-section="skill" data-track-topic={topic.topic}>
          <CardHeader>
            <CardTitle>{sentenceCase(topic.topic)}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-5">
            {topic.videos.length > 0 && (
              <section className="space-y-3">
                {topic.news.length > 0 && <SubHeading icon={PlayCircle}>Videos</SubHeading>}
                <VideoGrid videos={topic.videos} />
              </section>
            )}
            {topic.news.length > 0 && (
              <section className="space-y-3">
                {topic.videos.length > 0 && <SubHeading icon={Newspaper}>News</SubHeading>}
                <NewsList items={topic.news} />
              </section>
            )}
          </CardContent>
        </Card>
      ))}
    </div>
  )
}
