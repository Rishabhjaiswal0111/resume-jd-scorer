"""Record one clip of the product demo in a headless browser (see demo/README.md).

    uv run --no-project --with playwright==1.49.0 python -I demo/recording/record.py CLIP

CLIP is 1-5. Each clip is a separate run because the app does background work between
them (reading the JD, gathering prep, scoring) that is cut out of the video:

    1  team: Companies -> a few companies' openings -> Publish one
    2  team: the job's requirements -> practice questions -> review prep (hide
       off-topic videos) -> Approve
    3  candidate: sign in -> upload an updated resume -> Check my match
    4  candidate: the match result -> practice (open, note, tick) -> the approved prep
    5  team: Analytics for that job (match, prep and practice per candidate)

Clips are saved as demo/recording/clips/c<N>.webm (git-ignored). build.py joins them.
"""
# ruff: noqa: E501  (the cursor/caption overlay is JavaScript in a string)

import json
import shutil
import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

# ------------------------------------------------------------------ what the demo shows
WEB = "http://localhost:5173"
API = "http://localhost:8000/api/v1"
TEAM = ("demo@jdscorer.app", "demo1234")
CANDIDATE = ("siobhan.o.briain@students.example.edu", "demo1234")

OPENING_TITLE = "Assistant Manager - Unit Supply Chain"
OPENING_COMPANY = "diageo"  # company key, as in the Openings company filter
SECTOR = "FMCG"  # the Companies sector filter (option text starts with this)
COMPANIES_TO_SHOW = ["Unilever", "Mondelez", "Diageo"]  # last one has the opening
# Prep items the recruiter hides on camera, if the gathered prep has them (off-topic).
HIDE_VIDEOS = ["Assistant Hotel Manager", "Assistant Store Manager"]
# Synthetic resume (eval corpus). Must not be used by any other account: the app
# refuses "This exact resume file is already used by another account".
ROOT = Path(__file__).resolve().parents[2]
RESUME = ROOT / "eval/stress/samples/resumes/cv_062_supply_chain_mid.pdf"
# What the candidate writes on camera under their first practice question.
PRACTICE_NOTE = "At Northwind Labs I cut lead times with 6 suppliers; at Oakhaven I cut holding cost 29% at a 97% fill rate."

CLIPS = Path(__file__).resolve().parent / "clips"
SIZE = {"width": 1280, "height": 720}

# A visible cursor and a caption bar, kept across page loads.
OVERLAY = """
(() => {
  const add = () => {
    if (document.getElementById('demo-cursor')) return;
    const c = document.createElement('div');
    c.id = 'demo-cursor';
    c.style.cssText = 'position:fixed;z-index:2147483647;width:18px;height:18px;border-radius:50%;' +
      'background:rgba(67,56,202,.35);border:2px solid #4338ca;pointer-events:none;' +
      'transform:translate(-50%,-50%);left:-40px;top:-40px;transition:width .1s,height .1s';
    document.body.appendChild(c);
    const cap = document.createElement('div');
    cap.id = 'demo-caption';
    cap.style.cssText = 'position:fixed;z-index:2147483646;left:50%;bottom:28px;transform:translateX(-50%);' +
      'max-width:80%;padding:10px 18px;border-radius:12px;background:rgba(17,17,27,.86);color:#fff;' +
      'font:500 17px/1.35 Inter,system-ui,sans-serif;text-align:center;pointer-events:none;opacity:0;transition:opacity .25s';
    document.body.appendChild(cap);
    const saved = sessionStorage.getItem('demo-caption');
    if (saved) { cap.textContent = saved; cap.style.opacity = 1; }
    const pos = sessionStorage.getItem('demo-cursor');
    if (pos) { const [x, y] = pos.split(','); c.style.left = x + 'px'; c.style.top = y + 'px'; }
    addEventListener('mousemove', e => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px';
      sessionStorage.setItem('demo-cursor', e.clientX + ',' + e.clientY); }, true);
    addEventListener('mousedown', () => { c.style.width = c.style.height = '12px'; }, true);
    addEventListener('mouseup', () => { c.style.width = c.style.height = '18px'; }, true);
  };
  if (document.body) add(); else addEventListener('DOMContentLoaded', add);
})();
"""


# ------------------------------------------------------------------ helpers
def need(ok: object, why: str) -> None:
    if not ok:
        raise SystemExit(why)


def say(pg: Page, text: str, hold: int = 1600) -> None:
    """Show a caption (it stays across page loads until the next one)."""
    pg.evaluate(
        """t => { sessionStorage.setItem('demo-caption', t);
                  const c = document.getElementById('demo-caption');
                  if (c) { c.textContent = t; c.style.opacity = t ? 1 : 0; } }""",
        text,
    )
    pg.wait_for_timeout(hold)


def settle(pg: Page) -> None:
    pg.wait_for_load_state("networkidle")
    pg.wait_for_timeout(500)


def move_to(pg: Page, loc) -> None:
    loc.scroll_into_view_if_needed()
    box = loc.bounding_box()
    pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=18)
    pg.wait_for_timeout(250)


def click(pg: Page, loc, pause: int = 500) -> None:
    move_to(pg, loc)
    loc.click()
    pg.wait_for_timeout(pause)


def scroll(pg: Page, dy: int, steps: int = 12) -> None:
    for _ in range(steps):
        pg.mouse.wheel(0, dy / steps)
        pg.wait_for_timeout(35)
    pg.wait_for_timeout(400)


def pick(pg: Page, label: str, starts: str, pause: int = 1400) -> None:
    """Choose the option of a native <select> whose text starts with `starts`."""
    sel = pg.get_by_label(label, exact=True)
    move_to(pg, sel)
    value = sel.evaluate(
        "(s, t) => [...s.options].find(o => o.textContent.trim().startsWith(t)).value", starts
    )
    sel.select_option(value)
    settle(pg)
    pg.wait_for_timeout(pause)


def api_login(pg: Page, who: tuple[str, str]) -> None:
    """Sign in off camera (the cookie is shared with the page)."""
    pg.goto(WEB + "/login")
    r = pg.request.post(WEB + "/api/v1/auth/login", data={"email": who[0], "password": who[1]})
    need(r.ok, r.text())


def find_opening(pg: Page) -> dict:
    """The demo opening (id, job_id, published) from the API, by title and company."""
    r = pg.request.get(
        f"{API}/openings", params={"company": OPENING_COMPANY, "q": OPENING_TITLE, "limit": 20}
    )
    need(r.ok, r.text())
    items = [i for i in r.json()["items"] if i["title"] == OPENING_TITLE]
    need(items, f"Opening '{OPENING_TITLE}' at {OPENING_COMPANY} not found (closed?)")
    return items[0]


# ------------------------------------------------------------------ the clips
def clip1(pg: Page) -> None:
    pg.goto(WEB + "/login")
    settle(pg)
    pg.mouse.move(640, 360)
    say(pg, "Hiring team signs in", 1000)
    click(pg, pg.get_by_role("button", name="Use the demo account"), 1000)
    settle(pg)
    click(pg, pg.get_by_role("link", name="Openings", exact=True))
    settle(pg)
    click(pg, pg.get_by_role("link", name="Companies").first)
    settle(pg)
    say(pg, "76 companies' careers sites, read automatically", 1400)
    pick(pg, "Sector", SECTOR, 2000)
    click(pg, pg.get_by_role("link", name="Openings").first)
    settle(pg)
    say(pg, "Their open roles, company by company", 300)
    for name in COMPANIES_TO_SHOW[:-1]:
        pick(pg, "Company", name, 1500)
        scroll(pg, 300)
    pick(pg, "Company", COMPANIES_TO_SHOW[-1], 800)
    row = pg.locator("main li").filter(has_text=OPENING_TITLE).first
    row.scroll_into_view_if_needed()
    pg.wait_for_timeout(500)
    say(pg, "One button: Publish. Candidates see it and it becomes a job", 1000)
    click(pg, row.get_by_role("button", name="Publish"), 300)
    open_job = row.get_by_role("link", name="Open job")
    open_job.wait_for(timeout=60_000)
    move_to(pg, open_job)  # end on "✓ Published · Open job"; clip 2 opens the job
    say(pg, "Published: candidates can see it now", 2200)


def clip2(pg: Page) -> None:
    api_login(pg, TEAM)
    job = find_opening(pg)["job_id"]
    need(job, "Publish the opening first (clip 1)")
    pg.goto(f"{WEB}/jobs/{job}?tab=description")
    settle(pg)
    pg.mouse.move(640, 300)
    say(pg, "Requirements to score candidates against", 1400)
    scroll(pg, 450)
    pg.wait_for_timeout(800)
    click(pg, pg.get_by_role("tab", name="Interview prep"))
    settle(pg)
    questions = pg.get_by_role("button", name="questions")
    need(questions.count(), "No practice questions yet: answer the 'practice' prompt first")
    say(pg, "Likely interview questions, one per requirement", 500)
    click(pg, questions.first, 2200)
    click(pg, questions.first, 600)  # fold them away again
    say(pg, "Interview prep gathered: company, news and videos", 1200)
    scroll(pg, 700, 16)
    pg.wait_for_timeout(500)
    hidden = 0
    for title in HIDE_VIDEOS:
        card = pg.locator("div.flex.flex-col.gap-1").filter(has_text=title).last
        if card.count() == 0:
            continue
        if not hidden:
            say(pg, "The recruiter hides anything off-topic…", 300)
        click(pg, card.get_by_role("button", name="Hide"), 900)
        hidden += 1
    pg.keyboard.press("Home")
    pg.wait_for_timeout(700)
    say(pg, "…then approves it for candidates" if hidden else "Checked, then approved", 600)
    click(pg, pg.get_by_role("button", name="Approve"), 1800)


def clip3(pg: Page) -> None:
    pg.goto(WEB + "/login")
    settle(pg)
    pg.mouse.move(640, 360)
    say(pg, "A candidate signs in", 900)
    click(pg, pg.get_by_label("Email"), 100)
    pg.keyboard.type(CANDIDATE[0], delay=18)
    click(pg, pg.get_by_label("Password"), 100)
    pg.keyboard.type(CANDIDATE[1], delay=30)
    click(pg, pg.get_by_role("button", name="Sign in"), 1000)
    settle(pg)
    say(pg, "They update their resume", 600)
    click(pg, pg.get_by_role("button", name="Manage"))
    click(pg, pg.get_by_label("Make it my default"), 300)
    pg.locator("input[type=file]").first.set_input_files(str(RESUME))
    pg.get_by_text(RESUME.name).first.wait_for(timeout=60_000)
    pg.wait_for_timeout(1200)
    click(pg, pg.get_by_role("button", name="Done"), 600)
    say(pg, "The new job is in their list", 600)
    click(pg, pg.get_by_role("link", name=OPENING_TITLE).first)
    settle(pg)
    say(pg, "Check my match: scored against the job's requirements", 700)
    click(pg, pg.get_by_role("button", name="Check my match"), 2500)
    err = pg.get_by_role("alert")
    if err.count():
        raise SystemExit(f"The app refused the check: {err.first.inner_text()}")


def clip4(pg: Page) -> None:
    api_login(pg, CANDIDATE)
    pg.goto(f"{WEB}/my/jobs/{find_opening_as_team(pg)}")
    settle(pg)
    pg.mouse.move(640, 300)
    say(pg, "Their match, with strengths and what to work on", 2200)
    scroll(pg, 500)
    pg.wait_for_timeout(1200)
    scroll(pg, -500, 8)
    click(pg, pg.get_by_role("tab", name="Practice"))
    settle(pg)
    say(pg, "Practice: likely questions, what their resume doesn't show first", 1600)
    first = pg.locator("li button[aria-expanded]").first
    click(pg, first, 1600)
    say(pg, "What a good answer shows, and a private space to draft one", 600)
    click(pg, pg.get_by_label("Your answer (only you see it)").first, 100)
    pg.keyboard.type(PRACTICE_NOTE, delay=14)
    click(pg, pg.get_by_role("button", name="Save").first, 1000)
    click(pg, first, 400)  # fold it: it's ticked now
    ticks = pg.get_by_role("checkbox", checked=False)
    click(pg, ticks.first, 1200)
    click(pg, pg.get_by_role("tab", name="Prep"))
    settle(pg)
    say(pg, "Then they prepare with the approved content", 1500)
    scroll(pg, 650, 16)
    pg.wait_for_timeout(1500)


def find_opening_as_team(pg: Page) -> str:
    """The opening id, looked up with a team session in a separate request context."""
    ctx = pg.context.browser.new_context()
    try:
        p2 = ctx.new_page()
        api_login(p2, TEAM)
        return find_opening(p2)["id"]
    finally:
        ctx.close()


def clip5(pg: Page) -> None:
    api_login(pg, TEAM)
    pg.goto(WEB + "/analytics")
    settle(pg)
    pg.mouse.move(640, 300)
    say(pg, "Back to the team: Analytics", 1800)
    click(pg, pg.get_by_role("tab", name="Jobs"))
    settle(pg)
    click(pg, pg.get_by_role("link", name=OPENING_TITLE).first)
    settle(pg)
    say(pg, "Who applied, how well they match, how they prepared and practised", 3200)
    scroll(pg, 400)
    pg.wait_for_timeout(1500)


CLIP_FNS = {"1": clip1, "2": clip2, "3": clip3, "4": clip4, "5": clip5}


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in CLIP_FNS:
        raise SystemExit(__doc__)
    n = sys.argv[1]
    raw = CLIPS / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport=SIZE, record_video_dir=raw, record_video_size=SIZE)
        ctx.add_init_script(OVERLAY)
        pg = ctx.new_page()
        CLIP_FNS[n](pg)
        pg.wait_for_timeout(500)
        video = pg.video
        ctx.close()
        out = CLIPS / f"c{n}.webm"
        shutil.move(video.path(), out)
        browser.close()
    print(json.dumps({"clip": n, "video": str(out)}))


if __name__ == "__main__":
    main()
