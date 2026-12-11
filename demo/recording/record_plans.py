"""Record the plans and admin console demo (see demo/README.md, "Plans and console video").

    uv run --no-project --with playwright==1.49.0 python -I demo/recording/record_plans.py

Four clips, saved as demo/recording/clips/p1.webm … p4.webm; build them with
`build.py p plans-and-console`. Needs `make demo-plans` (run twice: once to add the jobs,
once after they're scored to ask for the fixes). It only looks: nothing is submitted, so
no data changes and no model call is made.

    p1 student on Standard (Kavya): My jobs (readiness, tracker) -> a job -> Fixes ->
       Find jobs (every company, as soon as found) -> Plan
    p2 student on Free (Meera): the feed 24 h later from 10 companies -> one fix, the rest
       locked -> Plan (the upgrade)
    p3 institute admin (Hill College, trial): seats, checks, invite code, cap, students
    p4 platform admin: clients -> one institute (meters, actions, History) -> Numbers ->
       Plans -> Switches
"""

import json
import shutil
import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I leaves the script dir out
from record import CLIPS, OVERLAY, SIZE, WEB, api_login, click, move_to, need, say, scroll, settle

DOMAIN = "demo.jdscorer.app"
PAID, FREE = f"kavya@{DOMAIN}", f"meera@{DOMAIN}"
HEAD = f"head@hill.{DOMAIN}"
FIX_JOB = "Assistant Manager - Unit Supply Chain"  # Kavya's job with fixes
INSTITUTE = "Hill College of Management"


def password(pg: Page) -> str:
    r = pg.request.get(WEB + "/api/v1/auth/demo")
    need(r.ok, "Start the app first (the demo password comes from /auth/demo)")
    return str(r.json()["password"])


def p1(pg: Page, pw: str) -> None:
    api_login(pg, (PAID, pw))
    pg.goto(WEB + "/my/jobs")
    settle(pg)
    say(pg, "A student on their own plan (Standard): the jobs they added", 1800)
    move_to(pg, pg.get_by_text("Almost").first if pg.get_by_text("Almost").count() else
            pg.get_by_text("Not yet").first)
    say(pg, "Each job: their match, how ready they are, and the next step", 2200)
    move_to(pg, pg.get_by_text("Interview").first)
    say(pg, "Their own application tracker", 1500)
    click(pg, pg.get_by_role("link", name=FIX_JOB).first, 400)
    settle(pg)
    click(pg, pg.get_by_role("tab", name="Fixes"), 400)
    settle(pg)
    say(pg, "Fixes: what to add for each requirement the resume doesn't show", 2400)
    scroll(pg, 300)
    say(pg, "Where it goes, and only if it's true: nothing is invented", 2400)
    scroll(pg, -300, 6)
    say(pg, "", 0)  # a caption stays up until the next one: clear it before moving on
    click(pg, pg.get_by_role("link", name="Jobs", exact=True).first, 300)
    settle(pg)
    click(pg, pg.get_by_role("tab", name="Find jobs"), 300)
    settle(pg)
    say(pg, "Find jobs: every company's openings as soon as we find them", 2000)
    move_to(pg, pg.get_by_role("button", name="Open Search"))
    say(pg, "Search job boards, or paste any job description", 1800)
    click(pg, pg.get_by_role("link", name="Plan", exact=True), 300)
    settle(pg)
    say(pg, "Their plan: what's used this month, and what each plan includes", 2600)


def p2(pg: Page, pw: str) -> None:
    api_login(pg, (FREE, pw))
    pg.goto(WEB + "/my/jobs?tab=find")
    settle(pg)
    say(pg, "On Free: the 10 companies they follow, plus Open Search…", 2000)
    move_to(pg, pg.get_by_text("new jobs shown after 24 h").first)
    say(pg, "…a day after we find each job (at once if it closes soon)", 2200)
    move_to(pg, pg.get_by_text("of your skills").first)
    say(pg, "A quick hint of how many of their skills each job asks for", 2000)
    say(pg, "", 0)
    pg.goto(WEB + "/my/jobs")
    settle(pg)
    move_to(pg, pg.get_by_text("left · Free").first)
    say(pg, "3 jobs a month on Free (+2 here for inviting a classmate), each fully matched", 2400)
    click(pg, pg.get_by_role("link", name="Plan", exact=True), 300)
    settle(pg)
    say(pg, "Standard: every company at once, videos, all practice and every fix", 2600)
    move_to(pg, pg.get_by_text("Invite a classmate").first)
    say(pg, "Invite a classmate: both get 2 more jobs", 2000)


def p3(pg: Page, pw: str) -> None:
    api_login(pg, (HEAD, pw))
    pg.goto(WEB + "/institute")
    settle(pg)
    say(pg, f"An institute on its 30-day trial: {INSTITUTE}", 2000)
    move_to(pg, pg.get_by_text("Trial ends").first)
    say(pg, "Seats, team and the trial's end at a glance", 2000)
    move_to(pg, pg.get_by_text("Match checks").first)
    say(pg, "Checks are pooled: quiet students' checks go to busy ones", 2400)
    move_to(pg, pg.get_by_text("Code").first)
    say(pg, "Students join with the institute's code", 1800)
    move_to(pg, pg.get_by_text("Each student: up to").first)
    say(pg, "A cap per student, set by our team when the cell asks", 1800)
    scroll(pg, 500)
    say(pg, "The team, and each student's use this month", 2200)


def ops_login() -> tuple[str, str]:
    """The ops demo login's email and password, from the API (one source)."""
    import urllib.request

    with urllib.request.urlopen(WEB + "/api/v1/auth/demo-logins", timeout=10) as res:  # noqa: S310
        ops = next(d for d in json.load(res) if d["key"] == "ops")
    return ops["email"], ops["password"]


def p4(pg: Page, pw: str) -> None:
    api_login(pg, ops_login())  # the ops login has its own password
    pg.goto(WEB + "/admin")
    settle(pg)
    say(pg, "The platform admin console: every institute and paying student", 2400)
    click(pg, pg.get_by_role("link", name=INSTITUTE).first, 300)
    settle(pg)
    say(pg, "One client: plan, usage this period, cost and every change", 2400)
    move_to(pg, pg.get_by_label("Action"))
    say(pg, "Extend a trial, change plan, grant, override a limit, suspend…", 2400)
    move_to(pg, pg.get_by_text("Why", exact=True).first)
    say(pg, "Every change needs a reason, and goes into History", 2200)
    scroll(pg, 500)
    pg.wait_for_timeout(1200)
    say(pg, "", 0)
    pg.goto(WEB + "/admin?tab=analytics")
    settle(pg)
    say(pg, "The numbers: booked revenue, trials, usage, cost, leads", 2800)
    pg.goto(WEB + "/admin?tab=plans")
    settle(pg)
    say(pg, "Plans are versioned: clients keep theirs until moved", 2400)
    pg.goto(WEB + "/admin?tab=controls")
    settle(pg)
    say(pg, "Switches to pause sign-ups, trials, matching or Open Search", 2400)


CLIPS_TO_RECORD = {"p1": p1, "p2": p2, "p3": p3, "p4": p4}


def main() -> None:
    raw = CLIPS / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    wanted = sys.argv[1:] or list(CLIPS_TO_RECORD)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name in wanted:
            ctx = browser.new_context(viewport=SIZE, record_video_dir=raw, record_video_size=SIZE)
            ctx.add_init_script(OVERLAY)
            pg = ctx.new_page()
            CLIPS_TO_RECORD[name](pg, password(pg))
            pg.wait_for_timeout(500)
            video = pg.video
            ctx.close()
            out = CLIPS / f"{name}.webm"
            shutil.move(video.path(), out)
            print(json.dumps({"clip": name, "video": str(out)}))
        browser.close()


if __name__ == "__main__":
    main()
