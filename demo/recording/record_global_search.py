"""Record the Global search demo clip (see demo/README.md, "Global search video").

    uv run --no-project --with playwright==1.49.0 python -I demo/recording/record_global_search.py

One clip, saved as demo/recording/clips/g1.webm; build it with
`build.py g global-search`. It only looks: nothing is published, edited or searched,
so it costs no credits and changes no data.

    team: Openings -> Company openings vs Global search -> the job boards each job came
    from -> MBA / Engineering tracks -> one job -> the Global search page (searches,
    schedule, credits, runs)
"""

import json
import shutil
import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I leaves the script dir out
from record import CLIPS, OVERLAY, SIZE, WEB, click, move_to, need, say, scroll, settle

# ------------------------------------------------------------------ what the demo shows
# Boards to point at in the list, in order (each must be on the first screens of the tab).
BOARDS = ["via JobLeads", "via SimplyHired", "via Indeed", "via LinkedIn"]
# A job whose apply page was checked open (LinkedIn answered 200 on 2026-12-04).
JOB_TITLE = "Order To Cash - Management Trainee/Assistant Manager"


HIGHLIGHT = """
(t) => {
  const walk = document.createTreeWalker(document.querySelector('main'), NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    const at = n.textContent.indexOf(t);
    if (at < 0) continue;
    const r = document.createRange();
    r.setStart(n, at); r.setEnd(n, at + t.length);
    const b = r.getBoundingClientRect();
    if (b.width === 0 || b.bottom < 0 || b.top > innerHeight) continue;
    const h = document.createElement('div');
    h.className = 'demo-mark';
    h.style.cssText = `position:fixed;z-index:2147483645;left:${b.left - 4}px;top:${b.top - 2}px;` +
      `width:${b.width + 8}px;height:${b.height + 4}px;border-radius:6px;pointer-events:none;` +
      'background:rgba(250,204,21,.35);outline:2px solid rgba(202,138,4,.9)';
    document.body.appendChild(h);
    return {x: b.left + b.width / 2, y: b.top + b.height / 2};
  }
  return null;
}
"""


def mark(pg: Page, text: str, hold: int = 1100) -> None:
    """Point at the first visible `text` in the page and box it in yellow."""
    spot = pg.evaluate(HIGHLIGHT, text)
    need(spot, f"'{text}' isn't on screen")
    pg.mouse.move(spot["x"], spot["y"], steps=18)
    pg.wait_for_timeout(hold)


def unmark(pg: Page) -> None:
    pg.evaluate("() => document.querySelectorAll('.demo-mark').forEach(e => e.remove())")


def count_boards(pg: Page) -> tuple[int, int]:
    """(openings, job boards) in the Open Search tab, from the API: the caption says
    what is really there."""
    r = pg.request.get(WEB + "/api/v1/openings", params={"origin": "global", "limit": 100})
    need(r.ok, r.text())
    items = r.json()["items"]
    return len(items), len({i.get("publisher") for i in items if i.get("publisher")})


def clip(pg: Page) -> None:
    pg.goto(WEB + "/login")
    settle(pg)
    pg.mouse.move(640, 360)
    say(pg, "Hiring team signs in", 900)
    click(pg, pg.get_by_role("button", name="Use the demo account"), 900)
    settle(pg)
    jobs, boards = count_boards(pg)
    click(pg, pg.get_by_role("link", name="Openings", exact=True))
    settle(pg)
    move_to(pg, pg.get_by_role("tab", name="Company openings"))
    say(pg, "Company openings: read from 76 companies' own careers sites", 2200)

    click(pg, pg.get_by_role("tab", name="Open Search"), 300)
    settle(pg)
    say(
        pg,
        f"Open Search: {jobs} fresher openings found on {boards} job boards across the web",
        2400,
    )
    say(pg, "Every job shows where it was posted", 400)
    for i, board in enumerate(BOARDS):
        if i == 2:
            unmark(pg)
            scroll(pg, 300)
        mark(pg, board)
    pg.wait_for_timeout(600)
    unmark(pg)
    scroll(pg, -600, 8)
    say(pg, "LinkedIn, Indeed, Shine, Glassdoor, JobLeads and more, in one list", 2000)

    chip = pg.get_by_text("Engineering ·").first
    click(pg, chip, 300)
    settle(pg)
    say(pg, "Split for students: Engineering…", 1800)
    click(pg, pg.get_by_text("MBA ·").first, 300)
    settle(pg)
    say(pg, "…and MBA", 1800)

    row = pg.locator("main li").filter(has_text=JOB_TITLE).first
    need(row.count(), f"'{JOB_TITLE}' isn't in the MBA list")
    click(pg, row.get_by_role("link", name=JOB_TITLE).first, 300)
    settle(pg)
    say(pg, "Each job keeps its employer, its board and the link to apply", 1500)
    mark(pg, "via LinkedIn", 1200)
    move_to(pg, pg.get_by_role("link", name="Apply page").first)
    pg.wait_for_timeout(1500)
    unmark(pg)  # the app changes page without reloading: marks would stay

    pg.go_back()
    settle(pg)
    click(pg, pg.get_by_role("link", name="Open Search").first, 300)
    settle(pg)
    say(pg, "The searches: role titles graduates are hired under", 200)
    mark(pg, "“graduate engineer trainee”", 900)
    mark(pg, "“management trainee”", 1400)
    unmark(pg)
    move_to(pg, pg.get_by_text("Next run").first)
    say(pg, "Runs on its own every 3 days, asking only for new jobs", 2000)
    move_to(pg, pg.get_by_text("Credits this month").first)
    say(pg, "Credits tracked against the monthly limit; repeats are served free", 2200)
    move_to(pg, pg.get_by_text("Runs", exact=True).first)
    say(pg, "Every run recorded: what was found and what it cost", 2400)


def main() -> None:
    raw = CLIPS / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport=SIZE, record_video_dir=raw, record_video_size=SIZE)
        ctx.add_init_script(OVERLAY)
        pg = ctx.new_page()
        clip(pg)
        pg.wait_for_timeout(500)
        video = pg.video
        ctx.close()
        out = CLIPS / "g1.webm"
        shutil.move(video.path(), out)
        browser.close()
    print(json.dumps({"clip": "g1", "video": str(out)}))


if __name__ == "__main__":
    main()
