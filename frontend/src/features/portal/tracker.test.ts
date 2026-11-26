import { describe, expect, it } from 'vitest'

import { Tracker, type Report } from './tracker'

function setup(
  opts: { visible?: boolean; section?: { section: 'skill'; topic: string } | null } = {},
) {
  let now = 1_700_000_000_000
  const state = { visible: opts.visible ?? true, section: opts.section ?? null, ok: true }
  const sent: { report: Report; beacon: boolean }[] = []
  const tracker = new Tracker(
    (report, beacon) => {
      sent.push({ report, beacon })
      return state.ok
    },
    {
      now: () => now,
      isVisible: () => state.visible,
      sectionAt: () => state.section,
      device: 'desktop',
    },
  )
  const advance = (seconds: number) => {
    for (let i = 0; i < seconds; i++) {
      now += 1000
      tracker.tick()
    }
  }
  const events = () => sent.flatMap((s) => s.report.events)
  return { tracker, state, sent, advance, events }
}

function el(html: string): HTMLElement {
  document.body.innerHTML = html
  return document.body.querySelector('[data-target]') as HTMLElement
}

describe('Tracker', () => {
  it('counts active seconds and the section in view, and stops after a minute idle', async () => {
    const t = setup({ section: { section: 'skill', topic: 'Python' } })
    t.advance(30)
    t.advance(60) // no input for a minute: the last 30 of these don't count
    await t.tracker.flush()
    const active = t.events().filter((e) => e.type === 'active')
    expect(active.map((e) => e.seconds)).toEqual([60])
    expect(t.events().find((e) => e.type === 'section')).toMatchObject({
      section: 'skill',
      topic: 'Python',
      seconds: 60,
    })
  })

  it('gives the section the time of the video playing in it, then of the pointer', async () => {
    const seen: unknown[] = []
    let now = 0
    const tracker = new Tracker(() => true, {
      now: () => now,
      isVisible: () => true,
      sectionAt: (focus) => {
        seen.push(focus)
        return null
      },
      device: 'desktop',
    })
    tracker.videoState('v1', 'play', 0)
    tracker.pointerAt(10, 20)
    now += 1000
    tracker.tick()
    now += 11_000 // the pointer went still: no longer a reliable signal
    tracker.videoState('v1', 'pause', 5)
    tracker.input()
    tracker.tick()
    expect(seen).toEqual([
      { playing: ['v1'], pointer: { x: 10, y: 20, at: 0 } },
      { playing: [], pointer: null },
    ])
  })

  it('does not count time while the page is hidden', async () => {
    const t = setup({ visible: false })
    t.advance(20)
    await t.tracker.flush()
    expect(t.events()).toEqual([])
  })

  it('records an article opened and the time away until the candidate came back', async () => {
    const t = setup()
    const link = el(
      '<section data-track-section="updates" data-track-topic="Funding"><a data-target target="_blank" href="https://x" data-item-id="n1" data-item-kind="news"> Big   news </a></section>',
    )
    t.tracker.click(link)
    t.state.visible = false
    t.advance(95)
    t.state.visible = true
    t.tracker.returned()
    await t.tracker.flush()
    const [open, back] = t.events().filter((e) => e.type.startsWith('news'))
    expect(open).toMatchObject({
      type: 'news_open',
      item_id: 'n1',
      label: 'Big news',
      section: 'updates',
      topic: 'Funding',
    })
    expect(back).toMatchObject({ type: 'news_return', item_id: 'n1', seconds: 95 })
  })

  it('labels buttons and other links; a video button is left to the player', async () => {
    const t = setup()
    t.tracker.click(el('<button data-target aria-label="Copy">x</button>'))
    t.tracker.click(el('<a data-target target="_blank" href="https://w">Wikipedia</a>'))
    t.tracker.click(
      el('<button data-target data-item-id="v1" data-item-kind="video">Play</button>'),
    )
    t.tracker.click(el('<p data-target>plain text</p>'))
    await t.tracker.flush()
    expect(t.events().map((e) => [e.type, e.label])).toEqual([
      ['click', 'Copy'],
      ['link_open', 'Wikipedia'],
    ])
  })

  it('measures seconds played and the furthest point, once per play', async () => {
    const t = setup()
    t.tracker.videoState('v1', 'play', 0)
    t.tracker.videoState('v1', 'play', 1) // buffering -> playing: not a second play
    for (let s = 1; s <= 40; s++) {
      t.tracker.videoPosition('v1', s)
      t.advance(1)
    }
    t.tracker.videoState('v1', 'pause', 40)
    t.tracker.videoState('v1', 'pause', 40) // already paused: ignored
    await t.tracker.flush()
    const types = t.events().map((e) => e.type)
    expect(types.filter((x) => x === 'video_play')).toHaveLength(1)
    expect(types.filter((x) => x === 'video_pause')).toHaveLength(1)
    expect(t.events().find((e) => e.type === 'video_watch')).toMatchObject({
      item_id: 'v1',
      seconds: 40,
      position: 40,
    })
    // A playing video keeps the page active even without input.
    expect(t.events().find((e) => e.type === 'active')?.seconds).toBe(40)
  })

  it('keeps a report that failed and sends it with the next one', async () => {
    const t = setup()
    t.state.ok = false
    t.tracker.emit('open')
    await t.tracker.flush()
    t.state.ok = true
    t.tracker.emit('click', { label: 'x' })
    await t.tracker.flush()
    const last = t.sent.at(-1)!.report
    expect(last.events.map((e) => e.type)).toEqual(['open', 'click'])
    // The retried event keeps its id, so the server stores it once.
    expect(last.events[0]!.id).toBe(t.sent[0]!.report.events[0]!.id)
    expect(last.visit_id).toBe(t.sent[0]!.report.visit_id)
  })
})
