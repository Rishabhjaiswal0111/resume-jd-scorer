const dateTime = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })

/** "14 Nov 2026, 11:13" in the viewer's locale. */
export function formatDateTime(iso: string): string {
  return dateTime.format(new Date(iso))
}

const dateOnly = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' })

/** "14 Nov 2026" in the viewer's locale. */
export function formatDate(iso: string): string {
  return dateOnly.format(new Date(iso))
}

/** A time spent: "45 s", "12 min", "1 h 5 min". Rounded to the minute from 1 minute up. */
export function formatSeconds(seconds: number): string {
  if (seconds < 60) return `${Math.max(0, Math.round(seconds))} s`
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes} min`
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  return m ? `${h} h ${m} min` : `${h} h`
}

/** "today", "yesterday", "3 days ago", then the date: when an opening was posted. */
export function formatDaysAgo(iso: string, now: Date = new Date()): string {
  const start = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const days = Math.round((start(now) - start(new Date(iso))) / 86_400_000)
  if (days <= 0) return 'today'
  if (days === 1) return 'yesterday'
  if (days < 14) return `${days} days ago`
  return formatDate(iso)
}

/** "just now", "12 min ago", "3 h ago", "yesterday", "5 days ago", then the date. */
export function formatAgo(iso: string, now: Date = new Date()): string {
  const minutes = Math.round((now.getTime() - new Date(iso).getTime()) / 60_000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  if (minutes < 24 * 60) return `${Math.round(minutes / 60)} h ago`
  const days = Math.round(minutes / (24 * 60))
  if (days < 30) return days === 1 ? 'yesterday' : `${days} days ago`
  return formatDate(iso)
}

/** How long something took: "850 ms", "4.3 s", "3 min 38 s". */
export function formatDuration(ms: number): string {
  if (ms < 1000) return `${Math.round(ms)} ms`
  const seconds = ms / 1000
  if (seconds < 60) return `${seconds < 10 ? seconds.toFixed(1) : Math.round(seconds)} s`
  const m = Math.floor(seconds / 60)
  const s = Math.round(seconds % 60)
  return s ? `${m} min ${s} s` : `${m} min`
}

/**
 * When applications close: "closes today", "closes tomorrow", "6 days left", then
 * "closes 3 Dec". Past: "closed". Counted in whole days in the viewer's time zone.
 */
export function formatClosing(iso: string, now: Date = new Date()): string {
  const closes = new Date(iso)
  if (closes.getTime() < now.getTime()) return 'closed'
  const start = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const days = Math.round((start(closes) - start(now)) / 86_400_000)
  if (days <= 0) return 'closes today'
  if (days === 1) return 'closes tomorrow'
  if (days < 14) return `${days} days left`
  return `closes ${formatShortDate(iso, now)}`
}

const dayMonth = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short' })

/** "17 Dec" this year, "30 Jun 2027" otherwise. */
export function formatShortDate(iso: string, now: Date = new Date()): string {
  const d = new Date(iso)
  return d.getFullYear() === now.getFullYear() ? dayMonth.format(d) : dateOnly.format(d)
}
