import type { SectionTime } from './api'

/** A section of the candidate's prep page, as the recruiter reads it. */
export function sectionLabel(s: Pick<SectionTime, 'section' | 'topic'>): string {
  switch (s.section) {
    case 'intro':
      return 'Introduction'
    case 'company':
      return 'About the company'
    case 'updates':
      return s.topic ? `Company news: ${s.topic}` : 'Company news'
    case 'role':
      return 'Role interview videos'
    case 'skill':
      return s.topic ?? 'Key skill'
  }
}
