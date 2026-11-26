/**
 * Records what a candidate does on their prep page and reports it every 15 s (and with
 * navigator.sendBeacon when the page is hidden or closed). docs/adr/0009.
 *
 * - Active time: one second per tick while the page is visible and the candidate did
 *   something in the last minute (or a video is playing).
 * - Section time: each active second goes to the section the candidate is attending to:
 *   a playing video's section; else the one under the mouse if it moved in the last 10 s;
 *   else the one nearest the middle of the screen (a short page fits on one screen, so
 *   the middle alone would credit one card with everything).
 * - Clicks: every link and button, by its label. An article opened in a new tab also
 *   records how long the candidate was away from the page (a rough reading time).
 * - Videos: play / pause / end, seconds played and the furthest position reached.
 *
 * Every event has its own id, so a report that is sent twice is stored once; a report
 * that fails is kept and sent with the next one.
 */

export type TrackEventType =
  | 'open'
  | 'active'
  | 'section'
  | 'click'
  | 'link_open'
  | 'news_open'
  | 'news_return'
  | 'video_play'
  | 'video_pause'
  | 'video_end'
  | 'video_watch'

export type TrackSection = 'intro' | 'company' | 'updates' | 'role' | 'skill'

export interface TrackEvent {
  id: string
  type: TrackEventType
  at: string
  section?: TrackSection
  topic?: string
  label?: string
  item_id?: string
  seconds?: number
  position?: number
}

export interface Report {
  visit_id: string
  sent_at: string
  device: 'phone' | 'tablet' | 'desktop'
  events: TrackEvent[]
}

/** Send a report; resolve true when it was accepted (or handed to the browser). */
export type Send = (report: Report, beacon: boolean) => Promise<boolean> | boolean

export interface TrackerOptions {
  now?: () => number
  idleMs?: number
  isVisible?: () => boolean
  /** Which section has the candidate's attention (see Focus). */
  sectionAt?: (focus: Focus) => Where | null
  device?: Report['device']
}

type Where = { section: TrackSection; topic?: string }

/** What the candidate is attending to right now. */
export interface Focus {
  playing: string[] // item ids of videos playing
  pointer: { x: number; y: number } | null // the mouse, if it moved recently
}

export const TICK_MS = 1000
const POINTER_FRESH_MS = 10_000
export const FLUSH_MS = 15_000
const MAX_QUEUE = 500
const SECTIONS = new Set<string>(['intro', 'company', 'updates', 'role', 'skill'])

export function newId(): string {
  const c: Crypto = globalThis.crypto
  // Typed as always present, but plain-http hosts (not localhost) don't have it.
  if (typeof c.randomUUID === 'function') return c.randomUUID()
  const b = c.getRandomValues(new Uint8Array(16))
  b[6] = (b[6]! & 0x0f) | 0x40
  b[8] = (b[8]! & 0x3f) | 0x80
  const h = Array.from(b, (x: number) => x.toString(16).padStart(2, '0')).join('')
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`
}

export function deviceFor(width: number): Report['device'] {
  return width < 640 ? 'phone' : width < 1024 ? 'tablet' : 'desktop'
}

function readSection(el: Element | null): { section?: TrackSection; topic?: string } {
  const host = el?.closest<HTMLElement>('[data-track-section]')
  const section = host?.dataset.trackSection
  if (!host || !section || !SECTIONS.has(section)) return {}
  return { section: section as TrackSection, topic: host.dataset.trackTopic || undefined }
}

function asWhere(found: { section?: TrackSection; topic?: string }): Where | null {
  return found.section ? { section: found.section, topic: found.topic } : null
}

/** The innermost tracked section containing the middle line of the screen, or the
 *  nearest one when the middle falls in a gap between cards. */
function sectionNearMiddle(): Where | null {
  const middle = window.innerHeight / 2
  let best: { el: HTMLElement; distance: number; height: number } | null = null
  for (const el of document.querySelectorAll<HTMLElement>('[data-track-section]')) {
    const r = el.getBoundingClientRect()
    if (r.bottom < 0 || r.top > window.innerHeight || !r.height) continue
    const distance = middle < r.top ? r.top - middle : middle > r.bottom ? middle - r.bottom : 0
    if (!best || distance < best.distance || (distance === best.distance && r.height < best.height))
      best = { el, distance, height: r.height }
  }
  return best ? asWhere(readSection(best.el)) : null
}

export function sectionInFocus(focus: Focus): Where | null {
  for (const id of focus.playing) {
    const el = document.querySelector(`[data-item-id="${CSS.escape(id)}"]`)
    const where = asWhere(readSection(el))
    if (where) return where
  }
  if (focus.pointer) {
    const where = asWhere(readSection(document.elementFromPoint(focus.pointer.x, focus.pointer.y)))
    if (where) return where
  }
  return sectionNearMiddle()
}

const clean = (text: string | null | undefined) =>
  (text ?? '').replace(/\s+/g, ' ').trim().slice(0, 120) || undefined

export class Tracker {
  readonly visitId = newId()
  private readonly now: () => number
  private readonly idleMs: number
  private readonly isVisible: () => boolean
  private readonly sectionAt: (focus: Focus) => Where | null
  private readonly device: Report['device']
  private queue: TrackEvent[] = []
  private activeSeconds = 0
  private sections = new Map<string, { section: TrackSection; topic?: string; seconds: number }>()
  private watching = new Map<string, { seconds: number; position: number }>()
  private playing = new Set<string>()
  private positions = new Map<string, number>()
  private lastInput: number
  private pointer: { x: number; y: number; at: number } | null = null
  private awayFrom: { itemId: string; at: number } | null = null
  private opened = false
  private sending = false
  private timers: ReturnType<typeof setInterval>[] = []
  private cleanups: (() => void)[] = []

  constructor(
    private readonly send: Send,
    options: TrackerOptions = {},
  ) {
    this.now = options.now ?? Date.now
    this.idleMs = options.idleMs ?? 60_000
    this.isVisible = options.isVisible ?? (() => document.visibilityState === 'visible')
    this.sectionAt = options.sectionAt ?? sectionInFocus
    this.device = options.device ?? deviceFor(window.innerWidth)
    this.lastInput = this.now()
  }

  // ------------------------------------------------------------ recording

  emit(type: TrackEventType, fields: Omit<TrackEvent, 'id' | 'type' | 'at'> = {}) {
    if (this.queue.length >= MAX_QUEUE) return
    this.queue.push({ id: newId(), type, at: new Date(this.now()).toISOString(), ...fields })
  }

  /** The candidate did something: the next minute counts as active. */
  input() {
    this.lastInput = this.now()
  }

  /** The mouse moved (desktop): where it rests shows what is being read. */
  pointerAt(x: number, y: number) {
    this.input()
    this.pointer = { x, y, at: this.now() }
  }

  /** One second passed. */
  tick() {
    for (const id of this.playing) {
      const w = this.watching.get(id) ?? { seconds: 0, position: 0 }
      w.seconds += 1
      w.position = Math.max(w.position, this.positions.get(id) ?? 0)
      this.watching.set(id, w)
    }
    if (!this.isVisible()) return
    if (this.now() - this.lastInput > this.idleMs && this.playing.size === 0) return
    this.activeSeconds += 1
    const pointer =
      this.pointer && this.now() - this.pointer.at <= POINTER_FRESH_MS ? this.pointer : null
    const at = this.sectionAt({ playing: [...this.playing], pointer })
    if (at) {
      const key = `${at.section}|${at.topic ?? ''}`
      const s = this.sections.get(key) ?? { ...at, seconds: 0 }
      s.seconds += 1
      this.sections.set(key, s)
    }
  }

  click(target: Element) {
    this.input()
    const el = target.closest<HTMLElement>('a, button, [role="button"], [data-track-label]')
    if (!el) return
    const item = el.closest<HTMLElement>('[data-item-id]')
    const itemId = item?.dataset.itemId
    const kind = item?.dataset.itemKind
    const where = readSection(el)
    const label = clean(el.dataset.trackLabel ?? el.getAttribute('aria-label') ?? el.textContent)
    // Playing a video in the page is recorded by the player (video_play), not twice.
    if (kind === 'video' && el.tagName === 'BUTTON') return
    if (el instanceof HTMLAnchorElement && el.target === '_blank') {
      if (kind === 'news' && itemId) {
        this.emit('news_open', { item_id: itemId, label, ...where })
        this.awayFrom = { itemId, at: this.now() }
      } else {
        this.emit('link_open', { label, ...where })
      }
      return
    }
    this.emit('click', { label, ...where })
  }

  /** The page became visible again: close an article round-trip. */
  returned() {
    this.input()
    if (!this.awayFrom) return
    const seconds = (this.now() - this.awayFrom.at) / 1000
    this.emit('news_return', { item_id: this.awayFrom.itemId, seconds: Math.round(seconds) })
    this.awayFrom = null
  }

  videoState(itemId: string, state: 'play' | 'pause' | 'end', position: number) {
    this.input()
    this.videoPosition(itemId, position)
    const pos = Math.round(position)
    if (state === 'play') {
      if (this.playing.has(itemId)) return // buffering -> playing again: not a new play
      this.playing.add(itemId)
      this.emit('video_play', { item_id: itemId, position: pos })
      return
    }
    if (!this.playing.has(itemId) && state === 'pause') return
    this.playing.delete(itemId)
    this.emit(state === 'end' ? 'video_end' : 'video_pause', { item_id: itemId, position: pos })
  }

  videoPosition(itemId: string, position: number) {
    if (Number.isFinite(position) && position >= 0)
      this.positions.set(itemId, Math.max(this.positions.get(itemId) ?? 0, position))
  }

  // ------------------------------------------------------------ reporting

  /** Turn the counters into events and send everything waiting. */
  async flush(beacon = false): Promise<void> {
    if (this.activeSeconds > 0) {
      this.emit('active', { seconds: this.activeSeconds })
      this.activeSeconds = 0
    }
    for (const s of this.sections.values())
      this.emit('section', { section: s.section, topic: s.topic, seconds: s.seconds })
    this.sections.clear()
    for (const [id, w] of this.watching)
      if (w.seconds > 0)
        this.emit('video_watch', {
          item_id: id,
          seconds: w.seconds,
          position: Math.round(Math.max(w.position, this.positions.get(id) ?? 0)),
        })
    this.watching.clear()

    if (!this.queue.length || (this.sending && !beacon)) return
    const events = this.queue.splice(0, 200)
    const report: Report = {
      visit_id: this.visitId,
      sent_at: new Date(this.now()).toISOString(),
      device: this.device,
      events,
    }
    this.sending = true
    let ok = false
    try {
      ok = await this.send(report, beacon)
    } catch {
      ok = false
    } finally {
      this.sending = false
    }
    if (!ok)
      this.queue = [...events, ...this.queue].slice(0, MAX_QUEUE) // retried next time
    else if (this.queue.length && !beacon) await this.flush()
  }

  /** Begin recording in the browser. Safe to call twice (React StrictMode). */
  start() {
    if (this.timers.length) return
    if (!this.opened) {
      this.opened = true
      this.emit('open')
    }
    this.timers.push(setInterval(() => this.tick(), TICK_MS))
    this.timers.push(setInterval(() => void this.flush(), FLUSH_MS))
    const onInput = () => this.input()
    const onPointer = (e: MouseEvent) => this.pointerAt(e.clientX, e.clientY)
    const onClick = (e: MouseEvent) => e.target instanceof Element && this.click(e.target)
    const onVisibility = () => {
      if (document.visibilityState === 'hidden') void this.flush(true)
      else this.returned()
    }
    const onHide = () => void this.flush(true)
    const listen = (target: EventTarget, type: string, fn: EventListener) => {
      target.addEventListener(type, fn, { capture: true, passive: true })
      this.cleanups.push(() => target.removeEventListener(type, fn, { capture: true }))
    }
    listen(document, 'click', onClick as EventListener)
    for (const type of ['pointerdown', 'keydown', 'scroll', 'touchstart'])
      listen(window, type, onInput)
    listen(window, 'mousemove', onPointer as EventListener)
    listen(document, 'visibilitychange', onVisibility)
    listen(window, 'pagehide', onHide)
    // The first report goes out at once, so "opened" shows without waiting 15 s.
    void this.flush()
  }

  stop() {
    this.timers.forEach(clearInterval)
    this.timers = []
    this.cleanups.forEach((fn) => fn())
    this.cleanups = []
    void this.flush(true)
  }
}
