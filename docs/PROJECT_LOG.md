# Project log: what we built, what we decided, and why

The running history of this project: each major change, the decision behind it, how it was checked, and what was left open. It exists so that anyone (a teammate, a future Claude Code session, or you in six months) can see **why** things are the way they are before changing them.

**Keep it current.** Every major change adds an entry at the top of the timeline: what changed, why, how it was verified, the commit, and any follow-ups. Expensive-to-reverse decisions also get an ADR in [`adr/`](adr/).

Related docs: [PLAN.md](PLAN.md) (roadmap) · [ops-runbook.md](ops-runbook.md) (ops) · [scoring-spec.md](scoring-spec.md) (score math) · [design-system.md](design-system.md) (UI) · [adr/](adr/) (architecture decisions).

## Where things stand (2026-12-11)

- **Working end to end:**
  - **Jobs and scoring:** sign in (or use the demo account), add jobs (PDF or pasted text, previewed first), drop many resumes on a job and watch them get scored in the background and ranked, and open a candidate for the scorecard next to the resume.
  - **Search:** search the whole resume database by keywords or pasted text and add results to a job.
  - **Interview practice:** likely questions per job requirement, ordered by each candidate's own gaps, with ticks and private notes; the team sees counts ([ADR-0016](adr/0016-interview-practice.md)).
  - **Interview prep:** a prep pack per job (company profile, news, videos), approved by the team, then a private prep link per candidate with engagement tracking ([ADR-0008](adr/0008-interview-prep-packs.md) to [ADR-0010](adr/0010-prep-content-safety.md)).
  - **Openings:** about 2,000 recent India openings from 76 companies' careers sites, job-board openings through Global search (scheduled, within a monthly credit budget, [ADR-0017](adr/0017-global-search-jsearch.md)), plus openings added by hand. Openings are filtered by track, role, city, company and level, show posted and apply-by dates, and are published to a shared candidate jobs page. Admins maintain the company list and start gatherings; recruiters see it read-only ([ADR-0012](adr/0012-job-openings.md) to [ADR-0014](adr/0014-opening-data-state-and-manual-openings.md)). The flow screen by screen is in [`screenshots/openings/`](screenshots/openings/README.md).
- **Roles:** admin, recruiter and candidate. Candidates sign up at `/signup` and see published jobs, their match and approved prep ([ADR-0015](adr/0015-candidate-accounts-and-prep-controls.md)).
- **Institutes and plans (2026-12-11):** every team account and student belongs to an institute, or is a student on their own plan. `admin` is the platform admin (`/admin` console); `org_admin` runs an institute (`/institute`). Limits, trials and the usage ledger are in [ADR-0018](adr/0018-institutes-plans-and-limits.md). `make billing who=…` explains any account's limits. Ops works from **Admin → Today** ([ADR-0020](adr/0020-ops-tab.md), [ops-runbook.md](ops-runbook.md)).
- **Demo candidates:** `make demo-candidates` adds 12 candidate accounts with analytics (run again once scoring and prep finish).
- **Demo:** four demo logins, each with its own password ([demo-accounts.md](demo-accounts.md), Demo logins): ops `ops@jdscorer.app` (the console), the demo team `demo@jdscorer.app` (Demo Institute's admin), a college student and an individual student. The Windows demo app opens any of them in a new tab, signed in. New accounts are recruiters; `make admin email=…` promotes one and `make users` lists roles.
- **Branch:** `feat/phase-1-core-pipeline` (pushed); no pull request yet, so CI has not run on it. Demo videos are kept locally only: the pre-commit hook refuses files over 1 MB.
- **LLM:** default Claude Haiku 5.5; the local `.env` stays on `manual/claude-session` (this Claude Code session answers prompts).
- **Timing:** every stage stores its duration; `make timings` reports p50/p95/max, including openings syncs and sources.
- **Outside calls:** every request to YouTube, Google News, Wikimedia, careers sites and the LLM is recorded with who and why; `make api-calls` reports it ([ADR-0011](adr/0011-api-call-tracing-and-youtube-retention.md)).
- **UI:** one design system ([design-system.md](design-system.md)). Busy buttons, progress bars and forms use shared components (`Button pending`, `ProgressBar` / `WorkInProgress`, `Field`).
- **Students on their own plan (2026-12-27):** Find jobs filters by role, level and city, sorts by **Best fit** (named skills, with what's missing) and adds many jobs at once; My jobs sorts by match and downloads a CSV with apply links.
- **Tests:** 549 backend + 89 frontend, plus browser walk-throughs (desktop, and 390 / 360 px phones).

## Standing rules (how we work)

| Rule | Why |
|---|---|
| Validate with real data; don't assume (APIs, prices, model ids, library behaviour, UI in a real browser) | Several plan assumptions turned out wrong (see 2026-11-14 entries) |
| Prototype first, then harden | Get a working flow in front of people before polishing edge cases |
| Commit + push only main features or important fixes | Meaningful history |
| New dependencies must be released at least 2 weeks ago; pin exact versions | Supply-chain safety |
| Never commit real candidate data (resumes, names, employers) | Privacy; the repo is on GitHub |
| UI follows [design-system.md](design-system.md); recruiter language; no cost or model on user pages | Consistent, client-ready UI; cost is admin data |
| Every feature updates the demo: seed it (`make demo…`, re-runnable), add it to `scripts/demo-ready.sh` (rebuild + a sign-in check), list accounts in `docs/demo-accounts.md` one email per row, reinstall `make demo-app` | The Windows **JD Scorer Demo** app is how the product is shown; what it doesn't seed or check can't be demoed |
| Any score-math change bumps `ENGINE_VERSION`; prompts are immutable once used (new `vN` file instead) | Old runs stay explainable and replayable |

---

## Timeline (newest first)

### 2026-12-27 · Students find and add many jobs: filters, Best fit by skills, Add selected, CSV (commit below)
- **Why:** the user asked to apply to 100 jobs with their own resume "using our product", and said anything done for them must be something a candidate can do too. Doing it through a student account showed what was missing for an experienced candidate:
  - The feed showed only the 100 newest of ~10,000 openings, with no level, role or city filter.
  - The fit hint couldn't be sorted on.
  - Jobs could only be added one at a time, and the hourly safety limit (20) stopped a paid plan short of its own 100 jobs.
  - There was no list to apply from.
- **What:**
  - **Find jobs (student feed):**
    - Role, Level and City filters, with counts. These reuse the Openings page's `Filters` / `_conditions` / `_facets`.
    - **Newest / Best fit** sort, and "x of N jobs".
    - Ticks with **Select N** (up to the jobs left) and **Add N**. The page calls the existing add endpoint once per job and stops at the first refusal.
  - **Best fit by named skills** (`app/openings/skills.py`, 62 skills):
    - Each opening's skills are worked out by `derive` and stored in `openings.skills` (migration 0027). Weights: mentions in the text, capped at 3, plus 5 when the title names the skill. Ranking is then set arithmetic: 0.37 s for 541 openings.
    - Fit = matched weight / (total weight + 8), so a job naming one skill can't look perfect.
    - Labels from real data: "Many" from 0.40 (top 10% of software jobs), "Some" from 0.20 (top quarter).
    - Cards show the top 3 **missing** skills.
    - This replaces the word-share hint. On real data that hint ranked Java full-stack roles first for a Python/Ruby resume.
  - **Hourly safety limit:** now max(setting, the plan's monthly jobs), so a plan can use its month in one sitting.
  - **My jobs:** Newest / **Best match** sort, an **Apply** link on each job, and **CSV** download (title, company, match, verdict, status, apply-by, link, added).
  - **Demo:** `demo-ready` works out skills for openings that lack them (a new "Openings' skills" step, also added to the Windows app). `make demo-app` reinstalled.
- **Checked with real data (the user's own search, a local student account on Intensive):**
  - Synced all 76 companies (182 new). Filled skills for 10,856 openings (110 s, ~10 ms each; nothing else changed).
  - In the browser: Find jobs → Software & IT → Senior / Manager / Mid / Leadership → Best fit → ticked 45 / 30 / 14 / 10 → Add. 99 jobs were added in about 22 s; all 100 were read and scored in about 20 minutes, with none failed. The CSV was downloaded from My jobs.
  - Results: median 56; 2 Strong fit, 65 Possible fit, 33 Weak fit; 24 scored 60 or more.
  - **Best fit vs the AI score, within these 100 (all "Many"):** Spearman 0.21; the old word share was 0.27. Both are weak at the top. Keyword fit narrows thousands of jobs to the right area, but only the AI score orders the best ones. A between-groups check (pick at random vs Best fit) was not done.
  - Tests: 549 backend (+2 feed / limit integration tests, +3 skills unit tests; the limit test fails without the fix) and 89 frontend. Migration 0027 down and up by explicit ids.
- **Found, not fixed:**
  - **Students' Open Search is off:** `STUDENT_SEARCH_MONTHLY_CREDITS` defaults to 0, so every search is refused "over budget", although paid plans list searches. This spends money, so it needs the owner's decision.
  - **Searches are India-only:** Open Search always sends `country=in`, so roles abroad can't be found.
  - **Platform feed queries are fresher-only;** experienced roles come from careers sites only.
  - **The software role family includes hardware and design roles** (e.g. "Senior DFT Engineer").
  - **"What to work on" doesn't merge gaps worded differently:** "Infrastructure as Code", "Terraform infrastructure as code" and "Infrastructure-as-Code and Policy-as-Code" are counted apart.
  - **Saving backend files during a sync stops it:** the dev API's `--reload` killed an in-process sync, which then blocked new ones for 30 minutes. It was marked failed by hand. Run syncs with `make openings` while editing.

### 2026-12-11 · Demo logins open in a private window; resumes: PDF only, preview, remove (`7a7c7d2`)
- **What:**
  - **Private windows:** the demo app's **Open as** buttons open the default browser privately (Edge InPrivate, Chrome / Brave Incognito, Firefox private), already signed in by the sign-in link. Nothing stays signed in after the window closes. The browser is read from Windows' default; Edge is the fallback. **Private window** (ticked by default) switches back to a normal tab. `--browser-command URL OUT` prints the command (here: `msedge.exe --inprivate …`).
  - **Students' resumes ([ADR-0015](adr/0015-candidate-accounts-and-prep-controls.md) §6, update):**
    - "PDF only, up to 10 MB" on the upload, checked before uploading (one file, PDF, not empty, ≤ 10 MB).
    - Every file the API refuses gets the same code and a message saying what to do. Checked live with real files: empty, Word, text, renamed text, over 10 MB, truncated, corrupt, password-protected, scanned, a blank page, 25 pages.
    - The same file again: "already in your resumes".
    - **Preview** of each resume (the PDF; the text on phones) and **Remove** (not the default; checked jobs keep theirs).
    - A plan that keeps one resume says a new one replaces it.
- **Found, and fixed:** `make demo-app` "failed once, then worked" because its PowerShell step exited 1 when there was no old Desktop shortcut to remove. It installs cleanly now.
- **Checked:**
  - Tests: 544 backend (+10 in `test_resume_library.py`: 8 refused files, the page limit, then preview, the file, a duplicate, another student's 404, the default kept, remove) and 89 frontend (+4 in `ResumesCard.test.tsx`).
  - Browser as the individual student at 1280 and 390 px: the preview opens (text on the phone), and a Word file is refused before uploading.
  - The installed demo app: 10 of 10 OK, the four buttons and the Private window box.

### 2026-12-11 · Four separate demo logins, opened from the demo app (`6d08559`)
- **What:**
  - **One login per kind of user, each with its own email and password** (`app/services/demo_logins.py`, the one source):
    - ops `ops@jdscorer.app` / `ops-demo-2026`: the platform admin, formerly `admin@jdscorer.app`, renamed with its history;
    - demo team `demo@jdscorer.app` / `demo1234`: now Demo Institute's admin, no longer the platform admin, so the console, company list and syncs are ops-only;
    - college student `college@demo.jdscorer.app` / `college-demo-2026`: Riya Menon in Demo Institute, matches 36 and 22;
    - individual student `student@demo.jdscorer.app` / `student-demo-2026`: Dev Malhotra on Standard, 2 jobs (46, 45), 12 fixes.
  - **Made by `make demo-plans`** through the real services: upload, match check, add job, a console plan change, fixes. Each run resets these logins' passwords to the documented ones.
  - **Sign-in links:** `GET /auth/demo-logins` lists them and whether each works; `GET /auth/demo-login/{key}` signs in and opens the app. Not in production.
  - **Demo app:** after start-up it shows **Open as** Ops / Demo team / College student / Individual student. Each opens a new tab on its own host (`ops.localhost:5173`, ...). The session cookie is per host, so all four stay signed in side by side. `demo-ready.sh` checks each login with its own password and passes the buttons to the app.
- **Found, and fixed:**
  - **The demo candidates' three openings were no longer published** (and would close on 17 Dec), so they had dropped off every student's list. `make demo-candidates` now keeps them open and publishes them again on each run.
  - **The plans video script** pointed at the removed cap field and the old admin email.
  - **The Accounts window's "Copy all"** ran long passwords into the next column.
- **Checked:**
  - Tests: 534 backend (+2 in `test_demo_logins.py`: four distinct logins and passwords, each link signs in as its user, a wrong password isn't "ready", an unknown login 404s, both routes 404 in production) and 85 frontend.
  - Browser: one profile with all four tabs; after all four signed in, each still shows its own user and home page.
  - The new demo app build: 10 of 10 OK, the four buttons shown, and the Accounts window lists the four logins.
- **Note:** the Diageo opening (a real careers-site job) closes on 11 Dec, so the students' Diageo job shows as closed from 12 Dec. Their scores and fixes stay.

### 2026-12-11 · Checks per student: set by our ops team, not the institute (`e164c1d`)
- **What:**
  - The institute admin can no longer set "Checks per student a month". `PUT /institute/student-cap` and its form are gone. The Institute page shows "Each student: up to N checks a month" when a cap is set.
  - Our ops team sets it from the console: the institute's client page → **Set checks per student** (number and why; empty removes the cap). It's written to History, and the client page shows it next to the usage.
  - Demo: Hill College has a cap of 30, set through that action (`make demo-plans`).
  - Docs: plan §7, §10.2 and U12; ADR-0018; the runbook ("Limit each student to N checks"); demo accounts.
- **Why:** you decided the cap is a commercial lever for the ops team, not a setting for the placement cell.
- **Checked:**
  - Tests: 532 backend and 85 frontend. The institute test now shows the old route answers 404 and the console action sets the cap (0 is refused). A student is still stopped at the cap, and the institute page shows the cap with no field.
  - Browser: the institute page at 1280 and 390 px, and the console action with "Checks a month".

### 2026-12-11 · The Windows demo app has everything up to the ops tab (`b9d5fcc`)
- **What:**
  - **Rebuild demo data** (`scripts/demo-ready.sh rebuild`) now also runs `make demo-plans`, so it creates the platform admin, the institutes, the students on their own plans, Kavya's fixes and the console history.
  - **Get demo ready** checks one sign-in of each kind: the team admin, five candidates, `admin@jdscorer.app`, an institute admin, and a Standard and a Free student. Its result line names the console sign-in.
  - **`make demo-plans` adds a 14-day trial offer** for `nisha@demo.jdscorer.app`, who has no account. It's made through the ops service, so Today and History show it.
  - **`docs/demo-accounts.md`:** one email per row (the app's Accounts window skipped the Hill College students' shared row), and "Where to look" rows for the offer.
  - **Reinstalled** with `make demo-app`.
- **Why:** the demo app is how the product is shown. It could neither rebuild nor check anything from the plans or console work.
- **Checked:**
  - `JDScorerDemo.exe --accounts-dump` lists the Hill students and the offer.
  - `JDScorerDemo.exe --check`: all 10 steps OK, including the new sign-ins. The answerer it started was stopped.
  - `make demo-plans` twice: the second run made nothing new.
- **Found:** the first `make demo-app` stopped at the Desktop copy without its message; the rerun installed cleanly (the new .exe was most likely still being scanned).
- **From now on:** a standing rule above.

### 2026-12-11 · Review: ops tab use cases and one consistent console UI (`962afb4`)
- **Ops tab fixes** ([ADR-0020](adr/0020-ops-tab.md), "Review"):
  - "Paid" became **New paying**: an upgrade between paid plans no longer counts.
  - The lookup is a POST, so emails stay out of URLs and access logs.
  - Two offers started at the same moment get a 422 instead of a 500.
  - The card shows only the trial buttons that apply ("On a paid plan" otherwise). Stop asks first. The pressed button shows its pending state.
  - Picking someone from a list scrolls to their card.
  - Phones get a stacked day list instead of a sideways table.
  - One section failing no longer blanks the whole tab.
- **Found by the review, fixed:**
  - Since Today became the default tab, **Back from a client page landed on Today**, not on the list it was opened from. Links from Clients, Numbers and Today now pass `useFromHere`.
  - Team accounts added from the console or the institute page weren't marked as confirmed (unlike `upsert_user`). `add_staff` marks them now.
- **One UI across the console** ([design-system.md](design-system.md)):
  - Shared `StatusBadge` and `HistoryItem`: an ended client was red on its page and grey in the list, and History read `client.extend_trial` in one place and "extend trial" in another.
  - Plain labels instead of codes: roles, plan names, meters (`Re-checks` added).
  - "Why" for every reason field.
- **Phone layouts and markup, app-wide:**
  - 14 responsive grids (console, institute, plan, candidate and prep pages) now start with `grid-cols-1`.
  - Three `Stat` rows are `<dl>`s.
  - The header nav fits all five team links at 360 px (it cut off "Institute").
- **Checked:**
  - Tests: 532 backend and 84 frontend. New cases: an institute's student is refused with a note; an upgrade isn't new paying; the lookup refuses GET; the card shows no trial buttons on a paid plan, and Extend / Stop once an offer is open.
  - Browser walk at 1280, 390 and 360 px: every console tab, a client page and Back from it, the institute page, and Kavya's and Meera's jobs and plan. No page scrolls sideways, and there are no console errors.

### 2026-12-11 · Ops tab: anyone by email, trials for any email, daily numbers ([ADR-0020](adr/0020-ops-tab.md)) (`62b635b`)
- **What:**
  - **Today tab,** now the first tab of `/admin`:
    - look up any email: account, institute, plan, own usage for 30 days, model cost this month, emails sent, trial offers, History;
    - Start / Extend / Stop trial for that email;
    - today's tiles and 14 days by day, counted in India time;
    - trials ending in 3 days, new this week, and email not confirmed.
  - **Console actions `start_trial` and `end_trial`,** also on the client page. A trial action on an institute's admin or recruiter email acts on the institute. On a student who joined with a code it is refused with a note.
  - **Trial offers** (migration 0026 `trial_offers`) for an email with no account: used when it signs up and confirms, even while trials are paused. One open offer per email, valid 30 days.
  - **Docs:** [ops-runbook.md](ops-runbook.md) (daily check, trials, common requests); plan §10.1; demo accounts; `.env.example` (`OPS_TIMEZONE`).
- **Why:** ops needed a way in by email (from a call or a mail), not a client list, plus one daily view of sign-ups, activity, trials and errors.
- **Checked:**
  - Tests: 532 backend (+4 in `test_ops.py`) and 83 frontend (+1). ruff, mypy, tsc, eslint and prettier are clean. Migration 0026 was tested up, down and up, and `alembic check` is clean.
  - On dev, today's eight counts matched direct SQL.
  - Browser at 1280 and 390 px: the lookup (Kavya), an offer to `walkthrough-check@example.com`, then stopping it (two History rows left on dev). No console errors besides the expected 401 before sign-in. The by-day table was trimmed to fit 1280 px.
- **Follow-ups:**
  - CSV and a date range on Today.
  - Make the follow-up lists direct queries once students number in the thousands (they reuse `list_clients`).

### 2026-12-11 · Demo for plans, institutes and the console; pricing docs updated (`5ff7e97`)
- **What:**
  - **`make demo-plans`:** a platform admin; institutes on Trial (day 22 of 30, 3 students) and Intensive; students on their own plans (Free, Trial invited by Meera, Standard set in the console with a reason, one not yet confirmed) with 6 real matches, a tracker and 12 fixes; console history. Accounts are in `docs/demo-accounts.md`. It goes through the real services and ledgers, and is safe to run again.
  - **Demo video** `demo/videos/2026-12-11_plans-and-console_v1.mp4` (1:38): Standard student, Free student, institute, admin console. Recorded by `demo/recording/record_plans.py`. It only looks: nothing submitted, no model calls.
  - **Pricing docs:** plan §6/§7 have the resume-fixes rows and §8 an 11 Dec note. competitors.md has our current plans and the season billing (Standard ₹1,374–1,674 per student a year instead of ₹2,748–3,348). The competitor PDF was rebuilt. Prices are unchanged.
  - **Small UI fix:** the institute page said "Trial · trial".
- **Found by the demo, and fixed:** adding an opening whose JD had already been read (the usual case once a second student adds it) failed with a 500. The prep step updated the job row in SQL, and reading `job.company` afterwards needed IO the async session can't do. The team's "Add to Jobs" had the same flaw. `job_service.create_job` now reloads the row. A regression test fails without the fix and passes with it.
- **Checked:**
  - The 6 demo matches were scored through the answerer (manual mode); scores are close to the earlier scores for the same resume and job.
  - Kavya's 12 fixes were written; `make billing who=kavya@demo.jdscorer.app` shows Standard v2, 2 of 30 jobs, and the change's reason.
  - The video's frames were checked against their captions; a caption that lagged into the next page is fixed by clearing captions before moving on.

### 2026-12-11 · Resume fixes for one job ([ADR-0019](adr/0019-resume-fixes.md)) (`5ff7e97`)
- **What:**
  - **The call:** a separate model call (`resume_fixes.v1`), made only when the student opens **Fixes**, once per scoring run. Its input is the requirements the resume misses or partly shows, plus the redacted resume. Its output is what to add, where, and only if it's true; it never invents experience.
  - **Storage:** `resume_fix_sets` (migration 0025), written by the worker; purpose and trigger `resume_fix`.
  - **Plans:** v2 of the student Trial, Standard and Intensive and the institute Trial and Intensive turn it on. Free sees 1 fix and "N more on Standard"; institute Standard doesn't offer it. There's no separate count and no payment.
  - **Catalogue:** now seeds by version (`catalog.VERSIONS`).
- **Why:** you chose a separate call (instead of one inside scoring) sold through the plan. It's the feature students pay competitors for.
- **Checked:**
  - **Migration:** up 0025 / down 0024 / up 0025 with explicit ids; `alembic check` clean.
  - **Tests:** 527 backend (3 new) and 82 frontend (3 new) pass; ruff, mypy, tsc, eslint and prettier are clean.
  - **Live on dev:** the v2 plans were seeded next to v1. Demo Institute (Standard) was refused, then allowed with a console override. A real match sent 12 gaps with the resume fully redacted, answered in manual mode, and 12 fixes showed (screenshots at 1280 and 390 px, no errors). The call is traced to the student. The override was cleared, and History shows both changes.
- **To do once you want it for existing clients:** console → Plans → move clients from v1 to v2. New sign-ups and new institutes get v2 already.
- **Dev data left:** Siobhán's fix set on the Diageo job, hidden now that the override is gone.

### 2026-12-11 · Institutes, plans and limits, the student's own flow, the admin console (built) (`5ff7e97`)
- **What** ([ADR-0018](adr/0018-institutes-plans-and-limits.md), plan Phases 0–6):
  - **Institutes split the data.** Migration 0024 turned the single workspace into "Demo Institute". Analytics, published jobs, programmes and prep blocks are per institute. Students join with an invite code. New `org_admin` role. `admin` is now the platform admin.
  - **Plans as data.** Versioned `plans`, `subscriptions` with overrides, seats and a per-student cap, a `usage_events` ledger (held → charged / refunded), and grants. Limits are enforced on Check my match, team uploads, publishing, added jobs, re-checks, Open Search, resumes, staff, programmes and seats. A plan that has ended is read-only.
  - **Trials and email.** Email code at sign-up (console backend in dev, the code shown on screen); the 7-day student trial starts when it's confirmed; a 30-day institute trial. The worker's upkeep ends trials, rolls periods and sends the 80% warning.
  - **The student's own flow.** Follow companies, the feed (Free: 24 h later, followed companies plus Open Search), add an opening, a search result or a pasted JD; readiness; gaps across jobs; tracker; invite a classmate; quick-fit hint. Free cuts: no videos, the top 3 questions, no notes.
  - **The admin console** (`/admin`): clients, a client's page with actions and History, plans and versions, switches, numbers. The institute's own page is `/institute`.
  - **Debugging:** `make billing who=…`, `make emails`, `make institute name=…`.
- **Why:** you asked to implement the plan, test it and review it, keeping everything trackable, debuggable and maintainable.
- **Checked:**
  - **Migration on dev:** up 0024 / down 0023 / up 0024 with explicit ids. 17 users, 9 programmes and 12 programme links kept. `alembic check` is clean.
  - **Tests:** 524 backend (507 before + 17 new) and 79 frontend (74 + 5 new) pass; ruff, mypy (app), tsc, eslint and prettier are clean. The 17 new integration tests cover U1–U20 plus the review findings:
    - the isolation walk over every team route;
    - two requests for the last unit, and for the last seat;
    - parallel trial ends, refunds;
    - Open Search cache, pool and crash.
  - **Live on dev data (API):**
    - Demo Institute on Standard: 15 of 100 seats, 2 of 6 staff, a pool of 3,000.
    - A demo student's published jobs (10) and scored jobs (3) match SQL.
    - A new student: sign-up → code → trial → Free (from the console) → follow 3 → feed → add a job (`job_added 1/3`, held) → `make billing` explains it.
    - "Booked ₹4,185" = ₹279 × 15 joined.
  - **Browser:** every new page at 1280 and 390 px, as student, institute student, admin and signed out. No console errors and no failed calls (the signed-out 401 on `/auth/me` is expected).
- **Found and fixed:**
  - **Fit hint:** all "Few" on real data. Recalibrated from the measured spread (median 0.067, top 10% from 0.133): now 1 many / 16 some / 83 few.
  - **Phone nav:** six staff links overflowed at 390 px; the nav row now scrolls on its own.
  - **Code review** (medium; 8 important, 2 minor; all fixed with tests):
    - jobs were made (and read by the model) before the limit check;
    - parallel trial ends made two subscriptions;
    - a resumed trial became a paid plan;
    - the last plan version could be retired;
    - a crashed Open Search stayed counted;
    - seat race at sign-up;
    - one account out of allowance blocked a team retry;
    - a late trial end left an old period;
    - a limit of 0 crashed;
    - an ended student trial couldn't be extended.
- **Not built:** payments (Phase 7: plans are switched on in the console), resume fixes (needs a new prompt), the weekly email.
- **To set before use:**
  - `STUDENT_SEARCH_MONTHLY_CREDITS` (0 = students can't search) and a paid JSearch plan;
  - `EMAIL_BACKEND=smtp` with SMTP settings outside dev.
- **Dev data left:** "Demo Institute" and its Standard subscription. The live-check student and the prompt it left waiting were removed.

### 2026-12-11 · Plan: plans, limits, trials and the admin console (proposed, not built) (`5ff7e97`)
- **What:** [plan-plans-limits-admin-console.md](plan-plans-limits-admin-console.md). It covers student plans (Free, 7-day reverse trial, Standard, Intensive), institute plans (30-day trial, Standard, Intensive, pooled checks), a billing change (joined students, season months), the `/admin` console, the data model and enforcement, 8 phases, and 20 use cases.
- **Why:** you asked for an admin dashboard to configure clients, limits and actions, with plans based on industry practice.
- **Found:** there is no institute (organisation) model; every team shares one workspace. Phase 1 splits data by institute before any limits. There is no email verification or rate limiting either (a risk for trial abuse).
- **Measured (dev, manual mode, tokens from stored files):** a match check costs ≈ ₹0.07, a JD read ≈ ₹0.08 and practice ≈ ₹0.06 at the stored Haiku 5.5 price. A prep pack averages 5 YouTube units. Limits are therefore set by need and abuse, not cost. Re-measure in API mode.
- **Open:** decisions D1–D5, D7–D11 in §14 (D6 confirmed: 24 h delay, companies from a dropdown).
- **Checked on the catalogue:** only 1.4% of openings close within a day, so the 24 h delay is fair but a weak upgrade reason. Only 43 entry-level jobs from 15 companies in a week of careers-site data, while 51 of 69 Open Search jobs are entry-level. So Free also gets the Open Search fresher feed, and the company dropdown shows fresher counts. Value ideas added in §6.4.
- **Same day, student plan reworked around the student's own flow** (you: Free shows jobs from 10 chosen companies 1 day late, 3 Open Search searches, 3–5 jobs added with JD read + match, lite prep from Wikidata and Google News). The student unit is now **job added**, the first read of a catalogue JD goes on the platform budget, and Free costs at most ≈ ₹1.3 a student a month. JSearch must move off the 200-credit tier first (third-party price ≈ ₹0.23 a credit).

### 2026-12-07 · Global search is "Open Search" on screen (`5ff7e97`)
- **What:**
  - Every label people see now says **Open Search**: the Openings tab (phones too), the header button, the admin page and its Edit card, the badge, the empty state, and the error messages.
  - The Published tab's origin filter and the Sector filter say it too. Migration **0023** renamed the stored name and sector of the feed row and its 41 jobs.
  - The display name is one constant (`jsearch.SECTOR`).
- **Why:** you asked for a more sale-able name and chose "Open Search" over Job Radar, Job boards, Off-campus jobs and Fresher Radar.
- **Kept:** "Global search" in code, API paths, query values (`origin=global`), keys and ADR-0017's title, so links, tests and history still work.
- **Checked:**
  - Migration on dev: up 0023 / down 0022 / up 0023 with explicit ids; rows checked after each step; `alembic check` clean.
  - 507 backend + 74 frontend tests pass; typecheck, lint and mypy are clean.
- **Note:** "OpenSearch" is Amazon's search product; check before using the name in a logo or trademark.
- **Follow-up:** the demo video (`2026-12-04_global-search_v1.mp4`) still says "Global search"; re-record it with `record_global_search.py`.

### 2026-12-04 · Global search: date range, closed jobs and credits written down (`5ff7e97`)
- **What:** ADR-0017 now has a "Date range" section, and its Consequences cover closed jobs that are still listed and jobs whose description asks for years of experience. A Global search demo video was recorded (see `demo/README.md`).
- **Date range:** a search's first run (or one more than 78 h after its last call) asks for `week`; every scheduled run (72 h apart) asks for `3days`. Undated jobs are dated when found and stay listed up to 7 days.
- **Closed jobs (you: "apply page is not found"):** "Associate Financial Analyst" (LinkedIn) was closed within a day ("No longer accepting applications", your screenshot) while Google still listed it.
  - My first reading said "taken down"; my second said "live, sign-in only". That was wrong: the page exists signed in, but the job is closed.
  - Without a login, LinkedIn answers 404 for it and 200 for 9 open jobs. Other boards mostly refuse scripts (401/403).
  - A link check (LinkedIn 404 = closed; 401/403/429 = can't tell) is proposed, not built. It waits for a second confirmed case.
- **Credits:**
  - The ledger shows 40 this month: the Dec 3 scheduled run (1) and the Dec 4 wording test (39).
  - Not in the ledger: the first hand-made API call on Dec 3 (1). **Checked 2026-12-07 against the OpenWeb Ninja dashboard:** 45 calls, 0 errors; 44 request ids match the ledger, and the 45th (`5d91f918…`) is the hand-made call, now the test fixture `search_fresher_india.json`. No test run spent credits. Real total on Dec 7: 45 / 200 (the app shows 44).

### 2026-12-03 · Global search: job-board openings through JSearch, scheduled, within a credit budget (`a53d8e3`)
- **What** ([ADR-0017](adr/0017-global-search-jsearch.md)):
  - **The feed:** a **Global search** entry in the company list (`source = "jsearch"`) runs its searches through JSearch, which reads Google for Jobs (LinkedIn, Naukri, Shine, Apna, …).
    - Admins edit the searches (one per line), pages per search, how often it runs, and experience / job-type filters, and can Test it.
    - Default: "fresher jobs in India", 1 page, every 24 h (≤ 30 credits a month).
  - **Storing:** each job is stored under its real employer, with `publisher` and `feed_key` (migration 0022). A job from a company whose careers site we read is dropped. Nothing is auto-closed.
  - **Credits:** a `jsearch_calls` ledger with one row per real call. The credit is held before the call, the amount charged is taken from `x-rapidapi-billing`, and a refused key costs 0.
    - Hard limit `JSEARCH_MONTHLY_CREDITS=200`; a run with none left is "skipped", not failed.
    - Cache `JSEARCH_CACHE_HOURS=12`: the same search again is free.
    - A recent search asks for the last 3 days only. Paging stops at a short page; no retries.
  - **Schedule:** the worker's upkeep starts due syncs every 5 min under the sync lock:
    - careers sites every `OPENINGS_AUTO_SYNC_HOURS` (12; the old setting was gone, now it is real);
    - each feed every `every_hours`.
    - A full sync reads a feed only when it's due. "Check now" runs it at once (cache and limit still apply). `OPENINGS_SCHEDULE_ENABLED=false` turns the schedule off.
  - **UI:**
    - Openings has a **Source** filter (Careers sites / Global search / Added by hand), a "Global search" badge, "via LinkedIn" and "Apply page".
    - Admin pages show credits used / limit, the next run, credits and saved pages per run, and "At most N credits a month" while editing.
    - The vendor is never named in the app.
  - `make timings` has a Global search section.
- **Why:** careers sites miss the Indian fresher market (Naukri / LinkedIn-only employers). You asked for it scheduled and triggerable, editable searches, tracked credits (200 a month), caching, a visible source, and very few real calls.
- **Checked:**
  - **API:** read from the search-v2 OpenAPI spec (the docs site is client-rendered). Then **one** real call (1 credit), whose answer is now the test fixture: `job_uid` as id, the en-dash job type, the billing header, field coverage.
  - **Live:** the dev server's scheduler ran the feed on its own: 10 jobs, 9 stored (S&P Global dropped as a careers-site company), 1 credit, cities and roles derived. Screenshots of the list (Source filter, badges) and the feed's admin page were checked.
  - **Tests:** 8 unit tests on the real answer. 9 integration tests:
    - employers as companies; nothing closed; the key in no `api_calls` / `jsearch_calls` row or URL;
    - cache hits cost 0; a full sync skips a feed that isn't due;
    - the monthly limit is never passed; no key means no call; a 401 costs 0;
    - paging stops at a short page; `3days` on re-runs;
    - the schedule starts due feeds and careers syncs, once;
    - query editing is cleaned and validated; Test hits the cache.
  - Suite: 504 backend + 72 frontend pass. Migration up 0022 / down 0021 / up 0022 with explicit ids; `alembic check` clean.
- **Found:**
  - The `db` test fixture builds its own settings from `.env`. Before it blanked `JSEARCH_API_KEY` and turned the schedule off, worker tests started real background syncs: those were the deadlocks and duplicate-seed errors in that run. Earlier test runs may have spent a few real credits.
  - The first scheduled full sync on dev failed only because the server reloaded the new model a minute before the migration ran.
- **Then, the same day (you: "companies job search and global search should be different"):**
  - Global search has its own page and API. It left the company list, can't be added as a company, and isn't counted as one.
  - The Openings page has three tabs: Company openings | Global search | Published. The Source dropdown is gone.
  - For maintainability, shared pieces got their own files: `FetchHistory` and `TestOutcome` (frontend), and `global_search_service` owns credit usage and Test.
  - For debugging:
    - a failed call keeps the API's error text;
    - `make global-search` shows credits, schedule and recent calls;
    - the fetch returns a named `FeedResult`.
  - Checked in a real browser at 1280, 390 and 360 px. The phones overflowed with three tabs, so the tabs use short labels there and the tab row scrolls; no page scrolls sideways now. 504 backend and 74 frontend tests pass.
- **2026-12-04, search wording for MBA and engineering students** (you: "make it real data, not junk; you can use credits, but the conclusion must be concrete"):
  - **What:**
    - the default is now 4 role titles: "graduate engineer trainee", "software engineer fresher", "management trainee", "entry level analyst";
    - runs every 72 h asking for the last 3 days, at most 40 credits a month;
    - the experience / job-type filters are removed (API, form, config);
    - undated jobs get the time they were found, and keep their earliest date;
    - placeholder employers are left out; the same job from two boards is kept once;
    - per-search notes: `left_out`, `undated`, `duplicates`.
  - **Why:** 39 real calls (39 credits, recorded in `jsearch_calls` as feed "experiment"). The table is in ADR-0017.
    - The old search brought ~2 relevant jobs per credit; the filters, OR, "via linkedin" and `exclude_job_publishers` gave 0–5.
    - Each chosen role title fills its page with ~7–10 relevant jobs.
  - **Found:** JSearch stopped sending posted dates (185 of 195 jobs). The parser dropped undated jobs, so a scheduled run would have paid and stored nothing. It is fixed and tested on the real undated answer (new fixture `search_get_undated.json`).
  - **Checked:**
    - the dev feed was switched to the new searches and run end to end from the cache (0 credits): 40 jobs → 32 stored, about 27 of them fitting MBA / engineering graduates;
    - the existing Track filter splits them (18 engineering, 12 MBA);
    - 507 backend + 74 frontend tests pass; ruff, mypy, typecheck, lint and prettier are clean.
  - Credits this month: 40 of 200.
- **Follow-ups:**
  - A Freshers filter for all sources (plan Phase 3). Seniority is title-based, so "Software Developer (Freshers Can apply)" shows as Mid level.
  - roles.toml tags a mechanical "Graduate Engineer Trainee" as software engineering (its track, engineering, is right).
  - Check OpenWeb Ninja's terms on showing descriptions on the candidate page.

### 2026-12-01 · Manual-mode prompts answered automatically; plain-text demo accounts (`a53d8e3`)
- **What:**
  - **`scripts/llm_answerer.py`** (`make answerer`): watches `backend/var/manual_llm/`. Each waiting prompt goes to headless Claude Code: `claude -p` with the request's own system prompt, no tools, and the request's JSON schema enforced by `--json-schema`. Up to 3 run at once. The answer is written atomically, so the API never reads a half-written file. A failed answer is retried after 2 min. Each answer's duration and cost are logged to `var/logs/llm-answerer.jsonl`. `ANTHROPIC_API_KEY` is removed from its environment, so it runs on the Claude Code sign-in, not the API. The model is `MANUAL_ANSWER_MODEL` (default `sonnet`).
  - `demo-ready.sh` and `start.sh` start it in manual mode; `stop.sh` stops it. The demo app's LLM row checks that Claude Code is installed and signed in (`claude auth status`), then turns green.
  - **Demo accounts in plain text:** the app's Accounts window has **Copy all** (aligned email / password / what it shows, grouped) and **Where to look** as plain sentences with full emails. There's no markdown anywhere in the app.
- **Why:** you asked for manual mode to answer on its own, and for account details you can read and paste easily.
- **Checked:**
  - Offline: the three prompts from the earlier live run (jd_parse, evaluate, practice) were answered in 13 s in parallel. Each validated against `RubricOutput`, `EvaluationOutput` and `PracticeOutput`, and matched the hand-written answers closely (Strong / Clear, same picture).
  - Live, nobody answering by hand: a new JD PDF was ready in 12 s; a new resume PDF was scored in 12 s (73, Possible fit, name read); practice was ready; nothing was left waiting. The test job was deleted. The candidate "Arjun Testcandidate" stays in the resume database (no delete API).
  - The .exe `--check` is now all green (exit 0), and the answerer kept running after the .exe's WSL session closed.
  - The accounts text was checked through the .exe: 16 accounts, and every "Where to look" sign-in is a full email.

### 2026-12-01 · Windows demo app: one click to get the demo ready (`a53d8e3`)
- **What:**
  - **`scripts/demo-ready.sh`** (`make demo-ready`): checks and starts, in order, tools, `.env` and packages, Docker (starts Docker Desktop), Postgres, migrations, API, web. It then signs in as the admin and 5 demo candidates, and counts LLM prompts waiting in manual mode. Each failure names the step and says what to do, with the last lines of that step's log. `stop` and `rebuild` (`make demo` + `make demo-candidates`) are sub-commands. Output is also saved to `var/logs/demo-ready.log`.
  - **`windows/DemoLauncher.cs`**: a WinForms app built with the C# compiler that ships with Windows (no installs). It checks WSL, the distro and the project first, then runs the script and shows each step as OK / Check / Failed with timings. It has buttons for Get demo ready, Open app, Accounts (shows `docs/demo-accounts.md`), Rebuild demo data, Stop and Copy report. While open it holds a `wsl.exe` process so Ubuntu stays up. `--check report.txt` runs it without a window.
  - **`make demo-app`** builds it into `%LOCALAPPDATA%\JDScorerDemo` with a `.ini` (distro and project path), copies `JD Scorer Demo.exe` to the Desktop (it reads that `.ini`) and adds a Start menu shortcut.
- **Why:** you asked for a Windows app that gets everything ready for a demo and says what's wrong if anything fails.
- **Checked:**
  - The script with an empty environment (as `wsl.exe` gives): warm run 4 s. After `stop`, a cold run brought up Postgres, API and web in about 12 s; all steps OK.
  - The real `.exe` from Windows, `--check`: all 10 steps OK, exit 0. With a missing project path: fails at the WSL step with the setup hint, exit 1.
  - The window, from screenshots at the display's scaling: the ready state, and a simulated API failure (a fake script) that shows the red step, "What to do", and the log opened on its own.
- **Accounts:** the app's **Accounts** window lists every sign-in from `docs/demo-accounts.md` (16: admin, 12 candidates, 3 test), with Copy email / Copy password, and the admin sign-in shows under the result. A parser test read all 16.
- **Manual mode is a warning, not OK:** the loaded demo data works as is, but a new JD or resume waits until Claude Code answers its prompt (up to 15 min). The .exe can't answer prompts.
- **Cold start with Docker Desktop closed** (quit with `docker.exe desktop stop`): the first run brought everything up but never finished. The `Docker Desktop.exe` launch kept the script's output pipe open, so the app still thought it was busy and Stop / Get demo ready did nothing. Fixed in `demo-ready.sh` and `start.sh` (detached launch with all output closed), and the app stops reading once it sees the result. Re-run: everything up in 19 s, a clean exit, nothing left running.
- **Live run, as the demo admin, with new fictional PDFs** (a "Product Analyst" JD and a resume, never seen before): JD PDF read → jd_parse prompt (10 requirements, company found) → resume PDF read, name and email replaced before the prompt → evaluate prompt → **95, Strong fit** → practice (11 questions) → prep pack ready. The prompts were answered in this session and checked against `RubricOutput`, `EvaluationOutput` and `PracticeOutput`. The test job was deleted afterwards. The candidate "Ritu Demoprofile" stays in the resume database, because the API has no delete for it.
- **Not checked:** a real port conflict (that test was blocked by a permission check), and a full Windows reboot.

### 2026-12-01 · Review of interview practice, a UI pass, and demo video v3 (`a53d8e3`)
- **What:**
  - **Retry for failed practice:** a set that failed (provider error, or a prompt left unanswered in manual mode) used to stay failed with no way back, and the team saw no reason. The team's Practice questions card now shows the reason and a **Retry** button (`POST /jobs/{id}/practice/retry`; 422 `PRACTICE_NOT_FAILED` for anything else). The worker writes it again.
  - **Practice on Analytics → job:** the per-candidate line adds "Practised N of M". A candidate who practised without opening prep no longer reads "Prep not opened".
  - **Counts can't overflow:** "Practised" is capped at the set's total, so a tick left from an older set can't show "12 of 10".
  - **Candidate job page tab in the URL** (`?tab=practice`), like the team's job page: a refresh or a shared link opens the same tab.
  - **Company page on phones:** a long careers URL pushed the page 15 px sideways at 390 px. It's now truncated.
  - **Demo video v3** ([demo/README.md](../demo/README.md)): 1:50, with a new opening and resume. It adds the practice questions (team), the Practice tab (candidate: open, draft, tick) and "Practised 2 of 15" (Analytics). `record.py` has the new steps and a `PRACTICE_NOTE` setting.
- **Why:** you asked for a review of the changes, a demo that includes practice, and a UI that is clean, unbroken and easy to debug.
- **Checked:**
  - **Browser sweep:** every team and candidate page (18 pages, including each job tab and an opened practice question) at 1280 and 390 px. No console errors, no failed API calls, no sideways scrolling after the two fixes. The one 401 is `/auth/me` on the sign-in page, which is expected.
  - **Tests:** the failed-set test now retries and gets 15 questions; a second retry gets 422. A new `TeamPracticeCard` test covers the reason and Retry.
  - **The demo ran on real data in manual mode:** 1 jd_parse (14 requirements), 1 practice (13 questions, 0 dropped; location gets none), 1 evaluate (50, Possible fit; 1 of 14 met). These were answered truthfully from the JD and resume. The video frames were checked at each step.
  - `make check` passes.
- **Demo data left in place:** Diageo "Assistant Manager - Unit Supply Chain" is now published. Siobhán has a match on it, with 2 questions practised and one drafted answer. `docs/demo-accounts.md` points at them.
- **Checked, not a bug:** the sync before recording found 752 new openings, far more than usual. None repeat an external id, and all were posted Nov 30–Dec 1 (the last sync was Nov 30 morning). Accenture alone had 188. 188 of them share a title and city with an older opening, because large employers repost the same role, but each has its own id.

### 2026-12-01 · Interview practice: likely questions per requirement, the candidate's gaps first (`a53d8e3`)
- **What:**
  - **Research first:** a teardown of Elevatescape, a placement-prep content library, in [research/elevatescape.md](research/elevatescape.md). Their content is generic (PDFs per sector); nothing reads the student's resume or a job.
  - **Practice questions per job:** after a JD is read, the worker writes one likely interview question per requirement, with 2–3 points a good answer shows. It uses one LLM call per JD (prompt `practice.v1`), shared by every candidate. Two general questions ("Tell me about yourself", "Why {company}?") are added in code.
  - **Candidate (new Practice tab):**
    - Questions are grouped by their own match: **To work on** (the resume doesn't show it, key requirements first), then **Strengths**, then **Always asked**.
    - Each question has a tick, "A good answer shows", "Your resume:" (only when there is evidence) and private notes.
  - **Team:**
    - The job's Interview prep tab lists the questions.
    - A new "Practice questions" section switch hides them from candidates.
    - The candidate list adds "Practised N of M". Counts only; notes are never sent to the team.
  - **Plumbing:**
    - Migration 0021 (`practice_sets`, `practice_answers`, plus 'practice' as an LLM purpose and call trigger).
    - `PRACTICE_ENABLED` setting and `python -m app.cli practice backfill`.
    - A practice section in `make timings`.
  - Decisions: [ADR-0016](adr/0016-interview-practice.md).
- **Why:** you asked to build what adds real value, plan it, and check that it does. After a match, candidates had a gap list but no next step, and the team saw "opened prep", not readiness. This uses what only we have (the rubric and each candidate's per-requirement result) at one LLM call per job.
- **Not built, and why:**
  - **Company quiz:** only 13 company profiles exist (8 with revenue).
  - **AI-graded answers:** one LLM call per answer. The saved notes are its future input.
  - **Aptitude tests:** commodity content.
- **Checked:**
  - **Real data:** `practice backfill` queued 25 sets, one per parsed JD. This session answered them in manual mode: 291 questions, 0 dropped by the checks, 6–14 per job. The location requirement ("based in Ranchi") correctly got no question.
  - **API, live:** Siobhán (38 on Diageo's Customer Marketing job) gets 9 "To work on" (key requirements first), 1 "Strengths" (budget) and 2 "Always asked". Ticks, notes, untick, unknown key (404), not applied (404), team on `/me` (403) and candidate on the team endpoint (403) were all checked.
  - **Browser:** 1280 and 390 px with no page errors and no sideways scroll. A tick showed on the team's list as "Practised 1 of 12".
  - **Found in the browser:** "Your resume: none" on missing requirements, because the evaluator stores the word "none" or "not stated". The line now needs evidence (`evidenced` / `partial_evidence`), with a test.
  - **Tests:** 487 backend (8 new: 5 unit, 3 integration covering order, privacy, the switch, a failed set and the setting off) and 71 frontend (3 new). Lint and types pass.
  - **Demo data:** my test ticks and notes were removed afterwards.
- **Incident while testing the migration:** my first `upgrade` failed on a constraint name. The `downgrade -1` I had chained after it then rolled back **0020 (programmes)**, not 0021. I re-applied it at once. All 9 programmes and their 12 candidates are back, because the downgrade had kept the names as text. Two things changed: the programmes got new ids and lost "created by", and a programme with no members (if any existed) would not have come back. Migration 0021 now round-trips on its own.
- **Open:**
  - The generate time in `make timings` (p50 42 s) is manual-mode answering, not the model.
  - The public prep link (`/prep/{token}`) has no Practice: there's no account to save against.
  - There is no "write new questions" button yet. A new prompt version re-queues through `practice backfill`.
  - Pure eligibility requirements ("graduating in 2027") still get a question. It's harmless, but could be skipped later.

### 2026-11-29 · Demo videos and their recording code kept in the repo (`a53d8e3`)
- **What:** a new [`demo/`](../demo/README.md) folder.
  - **`videos/`:** one file per version, named `<date>_v<N>.mp4`: v1 (2026-11-27, 1:31) and v2 (2026-11-29, 1:35, with the Companies tour).
    - Not in git: each is ~5 MB and the pre-commit hook refuses files over 1 MB (found at commit `a53d8e3`, 2026-12-04). They are kept on disk only.
  - **`recording/record.py`:** records the five clips in a headless browser, with a cursor and captions. It finds the demo opening by title and company, so no ids are needed.
  - **`recording/build.py`:** joins the clips into the next dated version and warns if it runs over 2 minutes.
  - **`recording/setup-libs.sh`:** unpacks Chromium's libraries on WSL without sudo.
  - **`README.md`:** the version table, the steps, and the rules a re-recording must respect (an unused resume, an opening that isn't published yet, a candidate who hasn't checked it).
- **Why:** you asked to keep the video, dated and versioned, and to keep the code for future demos.
- **Checked:**
  - `record.py` clips 4 and 5 were run from the repo.
  - `build.py` was run on real clips into a temporary folder: blank frames dropped, the speed-up applied (31.8 s became 27.9 s), and no blank or frozen frames in the output.
  - Lint passes.
- **Fixed in the builder:** the bundled ffmpeg (4.2) pads trimmed or sped-up video with a frozen last frame. `build.py` cuts by exact frame count instead.
- **Note:** the videos are about 5–6 MB each and will go into git when committed.

### 2026-11-29 · Company "open now" count matches the Openings list (`a53d8e3`)
- **What:** a company's "Open now" on Companies now leaves out openings past their apply-by date, as the Openings list and its company filter already did.
- **Why:** found while recording the demo. Companies said Diageo 25, Mondelez 17 and Unilever 17, while the Openings filter said 23, 15 and 16. The gap was openings whose closing date had passed but which were still on the careers site.
- **Checked:** a new integration test sets one opening's closing date in the past, then checks that the company count equals the Openings list total (1 = 1). The companies tests (5) and the 386 unit tests pass.
- **Also seen:** editing backend code while the API runs with `--reload` restarts it, and that kills a careers-site refresh in progress. The refresh stays "running" until the 30-minute stale rule marks it failed. Use `uv run python -m app.cli openings sync` (its own process) when you need a refresh during development.

### 2026-11-27 · One name per action across the UI (`a53d8e3`)
- **What:**
  - **One label per action:**
    - "Open job" (was also "View job")
    - one "Find in database" per job page (an empty-state copy was removed)
    - "Show again" (was also "Show it again")
    - "Apply" for candidates (was also "Apply on their site")
    - "Apply page" (was also "Application page")
    - "All jobs" (was also "Back to jobs")
    - "Check my match" (was also "Check match")
    - "Nothing published yet" in both Jobs and Openings
  - **Page titles match the nav or back link:** Openings, Companies, Search.
  - **Published count shown once:** in the Openings Published tab only (it was also in the link panel and a count line).
  - **Wording list:** added to the [design system](design-system.md) so new screens use the same words.
- **Why:** you asked to remove repeated or differently worded buttons and make wording consistent everywhere.
- **Checked:** every button and link label was listed from the source and compared. 68 frontend tests pass (two updated to the new labels), with no type or lint errors, and all 31 pages fit a 390 px phone.

### 2026-11-27 · Jobs = published openings; one Publish button (`a53d8e3`)
- **What:**
  - **Jobs list:** shows exactly the published jobs, with an Archived tab for the rest. "Published" is derived from the candidates' list, not stored, so the two can't disagree.
  - **Openings:** one **Publish** button. Once published it shows "✓ Published · Open job". "In Jobs", "Open in Jobs" and "Add to Jobs" are gone.
  - **Job page:** **Archive** (named that at your request, not "Unpublish") takes the job off the candidates' list and out of Jobs, keeping candidates and scores. It's team only: candidates get 403 on publish and archive, which is now covered by the roles test. An archived job shows a note, Publish and Delete; only archived jobs can be deleted.
  - **New job:** now **Add opening**. The New job page, its form and `POST /openings/{id}/job` are removed ([ADR-0015 amendment](adr/0015-candidate-accounts-and-prep-controls.md)).
- **Why:** you saw Jobs and Published with different counts. Real data: Jobs had 24 = 17 from published openings + 7 made with New job (the demo jobs). Published had 8, because 9 openings were unpublished in the hour before (the "Published" control unpublishes on click) and their jobs stayed in Jobs. You chose: unpublish archives, and New job becomes Add opening.
- **Checked:**
  - **Live API:** `/jobs` returns 8 and `/openings?published=true` returns 8; Archived holds 16 (the 9 unpublished + the 7 demo jobs).
  - **Browser:** desktop and 390 px. Jobs shows "Published 8 · Archived 16" and Openings shows "Published 8". Published rows have 8 "Open job" links; the job page shows Unpublish, or the archived note with Publish.
  - **Tests:** 92 backend integration tests pass. The new test walks through publish, unpublish (archived, data kept) and republish (same job back), plus the removed endpoint. 68 frontend tests pass; the removed New job form took its 2.
- **Open:** `make demo` still makes 7 jobs without an opening, so they land in Archived. They could be seeded as published openings instead.

### 2026-11-27 · Phone layout the same for every role (`a53d8e3`)
- **What:**
  - **Header:** on phones the staff nav gets its own row with Jobs, Openings, Search and Analytics spread evenly. Before, Analytics was pushed off the right edge by Score/Fit. Candidates (one link) keep it next to the logo. The single-row header starts at `md`; name and badges at `lg`.
  - **Overflow fixes:**
    - Job → Description was 505 px wide on a 390 px phone (one long word widened the grid column). Every responsive grid now starts at `grid-cols-1`, and document text breaks long words.
    - `Tabs` are tighter below `sm`, so Analytics' three counted tabs fit at 360 px.
  - **Stacked rows:** prep news puts Hide / Block under the headline (as video cards do). A company's careers-page reads stack date, result and timing. Programme names show in full, with the student count below.
  - **"• undefined":** some careers sites leave a placeholder list item. `html_to_text` drops it, and the 12 stored openings with it were cleaned. Three more have "undefined" glued to real text and were left as they are.
- **Why:** you said phone views and sections were not consistent or visible, for every role.
- **Checked:**
  - **Browser:** a headless browser screenshotted 30 pages at 390 and 360 px (staff, candidate and public: lists, details, every tab, forms, the public board) and measured overflow; none is left. The header was also checked at 640, 767, 768, 900, 1023, 1024 and 1280 px, for staff and candidate.
  - **Tests:** 70 frontend and 386 backend unit tests, including a new one for the placeholder bullet.
- **Open:** the public prep page (`/prep/{token}`) wasn't screenshotted, because tokens are stored hashed. It uses the same prep components as the candidate's Prep tab, which was checked.

### 2026-11-27 · Publish = add to Jobs; programmes as a list with per-job analytics (`a53d8e3`)
- **What:**
  - **Publishing:** publishing an opening now makes its job, so the JD is read and prep gathered before candidates arrive. A new `openings publish-jobs` CLI command backfills openings published before this change.
  - **Programmes:**
    - Programmes are a list the team keeps (`/programs`). Candidates pick one at sign-up; it's required while the list has any.
    - Migration 0020 moved the typed values into the list.
    - Analytics gained a Programmes tab, and each job has an analytics page (`/analytics/jobs/{id}`) showing applicants by programme, where picking a programme narrows the list ([ADR-0015 amendment](adr/0015-candidate-accounts-and-prep-controls.md)).
- **Why:** you asked for publishing and applying to be the same thing, with the JD parsed and prep made, and for each student to belong to a programme so analytics can show which groups engage with a job, with a drill-down.
- **Checked:**
  - **Real data:**
    - The migration moved 12 demo students into 9 programmes; the 3 `live-*` test accounts had none.
    - 12 of 17 published openings had no job. The backfill made 12 jobs: all JDs were read (answered in manual mode by the other Claude session's watcher) and prep finished for all 17.
    - Only 5 of 2,347 open openings have a description too short to publish.
  - **Per-job numbers:** checked against students. On Business Operations Analyst, MBA 2027 · Operations shows avg 91 (93 and 89) and 1 of 2 opened (Elena, 15 min).
  - **Tests:** 476 backend and 70 frontend. New tests cover: publish makes the job (twice gives the same job), the backfill, the programme list (public read, team-only changes, duplicates, in use), a required pick at sign-up, programme totals and the per-job breakdown, the Programmes tab drill-down, the job page filter and the manage page.
  - **Browser:** desktop and 390 px with no errors. On phones, programme names were being cut off; rows now stack.
- **Found on the way:** last round's `PrepPackView` had a type error that my check missed, because I ran `tsc -p .` instead of `npm run typecheck`. Fixed, and I use `npm run typecheck` from now on.
- **Open:**
  - Publishing an opening with a too-short description is refused. The workaround is adding it by hand with the full text.
  - The `live-*` accounts sit under "No programme".

### 2026-11-27 · Simpler screens for every role; accurate prep news (`a53d8e3`)
- **What:**
  - **Every role:** page and card subtitles that explained the obvious are removed, and labels are shorter. Dates read "3 days ago", and "Apply by Dec 17 (closes Dec 17)" is now "Apply by Dec 17".
  - **Candidate:**
    - The jobs page shows one resume line, with the full library and programme behind "Manage".
    - Job rows are three lines, with "Check match" where no match has been checked.
    - A match shows the score and one line, then "To work on" and "Strengths". All requirements are behind "Requirements: 8 of 10 met".
    - "Use another resume" opens the picker.
  - **Team, job prep tab:**
    - Engagement is four numbers, with details on request. The per-candidate list is dropped because the Candidates tab already shows it.
    - "What candidates see" comes first: share, approval and sections, with a one-line status.
  - **Team, analytics:** the to-do list is one row per action (short title · job, then names, then a button), and the totals are four numbers.
  - **Accurate data:**
    - Skill news only for named tools ([ADR-0010 amendment](adr/0010-prep-content-safety.md)).
    - Demo prep time is split unevenly across sections; before, every section showed the same 21 min.
- **Why:** you asked for a simple experience with accurate data and fewer words, for all roles.
- **Checked:**
  - **Word counts before → after:** candidate match page 319 → 110, candidate prep 273 → 120, candidate jobs 541 → 372, team prep tab 702 → 209, analytics 620 → 524.
  - **Browser:** 12 screens at 1280 and 390 px, with no errors and no sideways scroll.
  - **Tests:** 474 backend and 67 frontend. Tests were updated to the new wording, and a `news_worthy` unit test was added.
  - **Found on the way:** Vite served a stale module after the edits and every page rendered blank. Touching the files fixed it; this was a dev-server cache problem, not a code problem.
- **Open:** "Opened prep 10 of 17" counts applications whose prep isn't shared yet (waiting for approval).

### 2026-11-27 · Resumes per job, candidate identity, actionable analytics, demo candidates, better videos (`447175f`)
- **What:**
  - **Resumes:** each candidate keeps several resumes, one of them the default, and picks which resume to check each job with (or uploads one just for that job). Checking again re-scores the same application.
  - **Identity:** sign-up asks for the degree / programme. The team sees the account's name, email and programme everywhere a candidate appears.
  - **Analytics** (new nav item, team-wide):
    - "Needs attention" actions with buttons that open the right tab: approve prep, review reports, remind good matches, retry checks, no resume.
    - Combined numbers, then candidate and job lists you can search, filter and sort.
    - A profile for each candidate covering all their applications.
  - **Demo:** `make demo-candidates` adds 12 candidates on 3 jobs, scored through the real pipeline, with prep activity.
  - **Videos (rules v4):** English and professional only, ranked by quality. MBA roles get topics from their experience areas. Every job gets a shared HR-round search and a company-interview search ([ADR-0010 amendment](adr/0010-prep-content-safety.md)).
  - **Migration:** 0019. Decisions: [ADR-0015 amendment](adr/0015-candidate-accounts-and-prep-controls.md).
- **Why:** you asked for different resumes per job with a default, real names, emails and programmes in analytics, combined and individual analytics that lead to action, 10–15 demo candidates, and a check that YouTube suggestions add value in English.
- **Checked:**
  - **Backend:** 472 tests. New tests cover:
    - a per-job resume with the default unchanged, and another account's resume refused
    - every action type, the `mine` / owner rules, totals and the profile
    - the v4 rules, using real titles
  - **Frontend:** 67 tests, including the resume picker sending `resume_id`, dashboard actions linking to `?tab=prep`, the programme filter, and candidates being kept out of analytics.
  - **Live YouTube:** v2 had shown emoji and salary-bait titles, tiny channels and Hindi audio. v4 kept 6 clean videos for the Sales MT job, and the company searches keep only accounts whose English audio is stated (Asian Paints 2, AstraZeneca 2).
  - **Demo, end to end:** this session answered the 3 JD parses and 14 evaluations in manual mode. Analytics then showed 5 real actions (approve Consulting prep; a reported video; Noah and Tomas, strong fits who haven't opened prep; 2 candidates without a resume).
  - **Browser:** 7 screens at desktop and 390 px. A horizontal scroll on phones (four nav items; the candidate resume cards) was found and fixed.
  - **Found and fixed:**
    - the per-job resume never reached the server, because a formatter had re-wrapped the line the edit targeted
    - the candidate result repeated every requirement as a "strength"
    - in the pre-commit review: a byte-identical PDF from a second account attached to the first account's application. It is now refused with 409 `RESUME_IN_USE`.
    - in the pre-commit review: a re-upload of the same file overwrote the account's name with the name read from the PDF. Account-linked names are now kept (test added; 473 backend tests).
- **Open:**
  - BA and DevOps prep weren't re-gathered under v4: the refresh limit stopped it, and changing it in the database was declined. They re-gather on the next refresh after the limit passes.
  - Video language is inferred from text when YouTube doesn't state it.
  - The earlier `live-*@students.example.com` test accounts are still in the dev database.

### 2026-11-26 · Three roles: admin, recruiter, candidate; prep controls before candidates see it (`447175f`)
- **What:**
  - **Candidate accounts:** sign up at `/signup`, then see only published jobs (`/my/jobs`). They upload a resume, check their match against a job (score, strengths, gaps, each requirement in plain words), and open the job's interview prep. Every team page and API answers them 403; `/me/*` answers the team 403.
  - **Admin-only gathering:** starting an openings search (`POST /openings/sync`, the Refresh button) is admin-only. Recruiters see everything else and publish.
  - **Prep controls:** "Share prep / Show nothing", per-section switches (company, company news, role videos, key skills), Hide (this job), and **Block** (every job and account, also future gatherings), with a team-wide blocked list and "Allow again". Approval works as before.
  - **Analytics:** candidates' in-account prep activity feeds the same job analytics and per-candidate drill-down; their applications show as "Applied".
  - **Migration:** 0018. Decisions: [ADR-0015](adr/0015-candidate-accounts-and-prep-controls.md).
- **Why:** you asked for the three roles to be implemented correctly and tested with several candidates.
- **Checked:**
  - **Backend:** 447 tests. A new test file covers 2 team accounts and 3 candidates, end to end. Removing the staff guard, the block filter or the admin check each makes the tests fail.
  - **Frontend:** 64 tests (10 new: role routing, sign-up, admin-only Refresh, candidate jobs and match, section switches, show nothing, block and unblock).
  - **Live app, real database:** 3 candidate accounts signed up, using the synthetic test resumes.
    - **Matches:** two were scored against the demo "Management Trainee - Sales" job (prompts answered in manual mode): 15, Not eligible, which is right because neither resume is from the MBA 2027 batch, a knock-out. The third was refused with RESUME_MISSING.
    - **Prep controls:** a section switched off, a blocked article and show-nothing all took effect for candidates.
    - **Analytics:** 2 invited, 2 opened, 1 engaged, with a per-candidate drill-down.
    - **Restored:** the demo job's settings were put back and the test article unblocked afterwards.
  - **Browser:** desktop and 390 px, no page errors, no horizontal scroll.
  - **Found and fixed:** the summary sentence was repeated as a "gap" on the candidate's result.
  - **Unrelated fix:** a stale config test (≤ 70 enabled companies) failed after the earlier "all 76 on" change, so its limit is now 80.
- **Open:**
  - The 3 `live-*@students.example.com` test accounts and their 2 applications on the demo job are still in the dev database.
  - Recruiters can't add their own links to a pack; editing is hide, block and sections.
  - The recruiter's list names an applicant from their resume, not their account name.

### 2026-11-26 · All 76 openings companies switched on (`447175f`)
- **What:** Ameriprise, Tide, Grab, Mindtickle, Druva and HackerRank are now on, both in `companies.toml` and in the live `opening_companies` rows. All 76 companies are now on.
- **Why:** they had been shipped `enabled = false` with no reason recorded, and they had never been fetched. When checked, every one of them answered and had India openings.
- **Checked:** a full `make openings` run: 76 of 76 companies, 0 failed, 1,951 openings (172 new). Results for the six: Ameriprise 12 found, Grab 5, Tide 4, HackerRank 1, Mindtickle 1, Druva 0 (it has 10 India jobs, none posted in the last 7 days).
- **Follow-up:** if a company is ever turned off, write the reason in its notes.

### 2026-11-26 · Every outside call traceable; YouTube data re-checked within 30 days (`447175f`)
- **What:**
  - **`api_calls`:** one row per request to an outside service: service, operation, outcome (e.g. `quotaExceeded`), duration, YouTube units. Each row also records who and why: trigger, user, job, prep gathering. Model calls (`llm_calls`) gain the same who and why. The API key is never stored.
  - **`make api-calls`:** the report, filterable by service, user, job and trigger. It includes YouTube quota today (Pacific day) and a "Not attributed" check.
  - **YouTube's 30-day rule:** stored videos still in use are re-checked from day 25 with one details call per job. There are no new searches. They get a fresh title and views, and the content rules run again. Anything not renewed by day 30 is deleted, and copied titles are replaced. `make prep-recheck` runs it now; the API worker runs it hourly.
  - **Daily search budget:** now counted from `api_calls`.
  - **New note** when YouTube finds videos but refuses the details check.
  - **Migration:** 0017.
- **Why:** you asked that every API call be traceable: where it goes, and from whom. YouTube's Developer Policies (III.E.4) allow API data to be kept for 30 days unless refreshed. Your goal of keeping the links for good is met by refreshing them, which costs no search.
- **Found on the real key:**
  - Google's quota page shows "Queries per day" = 0, while "Search Queries per day" = 100.
  - So searches work and the video-details check is refused. No video can pass the checks until Google approves more quota, via an API compliance audit (form linked from Developer Policies III.D.3).
- **Checked:**
  - 444 backend tests pass (8 new), and lint and typecheck pass.
  - A deliberately broken re-check makes the tests fail.
  - 54 frontend tests pass.
  - **Real app, every kind of call:**
    - **Refresh** on the demo DevOps job: 8 rows, all `refresh` / demo@jdscorer.app. 5 searches OK, 2 news OK, 1 `videos.list` `quotaExceeded`.
    - **A temporary account** (deleted afterwards) recorded these triggers: `jd_ready`, `company_changed`, and `jd_parse` (LLM).
    - **The admin** recorded these: `company_test`, `openings_sync` ("Check now" on one company), and `opening_detail` (an opening page read).
    - **The CLI price lookup** recorded `price_lookup`.
    - **The re-check on real YouTube:** refused, so retried in 6.0 h. After 30 days the video was deleted.
    - **Attribution:** no call was unattributed, and the key was in none of the rows.
  - **Browser:** the new YouTube note on the prep tab shows on desktop and on a 390 px phone, with no page errors (`var/screenshots/api-calls/`).
  - **Data:** the walk-through's `api_calls` rows were kept, because they're real quota use that today's search budget counts.
  - **New YouTube key (same day):** the old key's project had "Queries per day" at 0. A key from another project answers `videos.list` with 200; it's stored in `.env` only.
    - **Real gathering** on the demo DevOps job: 5 searches and 3 `videos.list`, all OK, 8 units, 1.7 s.
    - **Result:** 15 videos stored, 3 for each of the role, AWS, GitHub Actions, Kubernetes and Terraform.
    - **First real run of the content rules (ADR-0010):** 54 results dropped: 14 `too_short`, 13 `few_views`, 9 `too_old`, 7 `off_topic`, 7 `not_interview`, 2 `category_24`, 2 `clickbait_punctuation`.
- **Open:**
  - The re-check hasn't run on a 25-day-old real video yet. The details call it uses now works.
  - The report is CLI only; there's no admin page.

### 2026-11-26 · Openings: full site data, one format, manual openings, state rules, progress everywhere (`960388d`)
- **What:**
  - **Everything a site returns is stored** (`raw`, `raw_detail`, `location_raw`). The closing date and exact posted date come from Workday, Oracle and SuccessFactors job pages and show as "Apply by 3 Dec (6 days left)" on the list, the opening and the candidate page.
  - **One format:** cities from a list in `companies.toml` (with aliases), a City filter, and job type as Full time / Internship / Contract / Part time. `derive()` is the one place shown fields are set; `make openings-rederive` re-applies it from stored data.
  - **Add an opening by hand** (any team member) with apply link and last day to apply; publish at once. Only who added it, or an admin, can edit, close or reopen it.
  - **State rules:**
    - the job page's fields survive list re-reads;
    - why an opening closed is recorded (`gone_from_site` / `closed_by_team`, or worked out as `past_closing_date`);
    - editing never reopens;
    - a closed opening can't be published (409).
  - **Debugging:** `make opening id=…` shows one opening's stored, derived and raw data. Sync status reports progress (`companies_done` of `companies`).
  - **UI:**
    - Openings page simplified: Add opening and Companies in the header, the candidate link only on the Published tab, one search box, two filters per row on phones.
    - Companies totals in plain words.
    - `Button pending`, `ProgressBar` / `WorkInProgress` and `Field` applied across the whole app, so busy and progress look the same everywhere.
- **Why:**
  - Users asked to store every field the sites give and to add openings by hand.
  - Locations came in many spellings ("bangalore, India", "IND-Bangalore-TowerE,RMZ Infin") and job types in 7.
  - Busy states were four different styles, and there was no progress bar even where the total was known.
- **Checked:**
  - **Tests:** 436 backend tests (normaliser cases taken from real stored values; SQL-level checks that a re-read keeps the page's data; manual add / edit / close / reopen / 403 / 409) and 54 frontend tests. ruff, mypy, eslint, tsc and prettier are clean.
  - **Real data:**
    - A full sync of 70 companies: 1,975 openings, 919 s, 1,997 requests.
    - Closing dates: 707 Workday openings, 87 Oracle, 94 SuccessFactors.
    - After `rederive`: 2,065 of 2,253 openings have a city.
  - **Bug found and fixed:** a JSON-`null` bug would have wiped stored pages on the next sync.
  - **Browser:** a 21-step flow covering admin, recruiter, candidate and phone, with no console errors and no overflow at 390 px. Screenshots are in `docs/screenshots/openings/`.
- **Decisions:** [ADR-0014](adr/0014-opening-data-state-and-manual-openings.md).
- **Open:**
  - Workday pages beyond the per-company cap fill in over the next syncs.
  - About 190 openings still have no city (the site gave none or only an office name).

### 2026-11-26 · Companies & careers pages section; admin / recruiter roles (`960388d`)
- **What:**
  - **Companies & careers pages** (from the Openings page) shows each company with its careers-page link, source, last checked (OK / failed and why), openings open now, last time taken and usual time.
  - **Totals:** companies on, the last full sync and how long it took, openings / requests, failing sites, and the last 10 syncs.
  - **One company:** its page lists every read (found / new / closed, requests, list time and description time).
  - **Admins:** **Add company** (paste careers URL → Fill in → Test against the live site → Save), Edit, Turn off/on and Check now.
  - **Recruiters:** the same pages, read-only.
  - **Candidates:** no access (they have no account; only the public jobs page).
  - **Roles:** `users.role` is admin or recruiter. Every change endpoint requires admin (403 otherwise). The demo account is an admin. `make admin email=…` and `make users`.
  - **Company list:** moved to the `opening_companies` table, seeded once from `companies.toml` (`make openings-import` adds new file entries) ([ADR-0013](adr/0013-company-list-and-roles.md)).
- **Why:** the placement team needs to see where openings come from, whether each site still works and how long it takes, and to add companies without code. The list is shared by every account, so only admins change it.
- **Checked:**
  - **Tests:** 392 backend (4 new API tests: recruiter read-only with 403 on all five write endpoints, 401 without a session, the add / test / edit / turn-off / check-now flow, the file-seeded-once rule, role kept on password reset) and 46 frontend.
  - **Live:** URL detection on real addresses (Lever, Greenhouse, Workday; EY recognised as already listed). Test against live sites: Zepto, PhonePe, Postman and Uber are not on these systems (404, shown as such). FamPay worked and was added through the UI; Check now read it in 1.9 s.
  - **Browser walk-through, 20 screenshots** in [screenshots/openings/](screenshots/openings/README.md): admin, recruiter and candidate views, desktop and 390 px phone, no browser errors and no horizontal scroll.
- **Open:**
  - **No delete:** companies are only turned off (keeps history).
  - **Seed only:** the TOML is read only when the table is empty or on `make openings-import`.

### 2026-11-26 · Job openings from 69 companies' careers sites; publish to a candidate jobs page (`960388d`)
- **What:**
  - **Openings page** (`/openings`, nav "Openings"): India openings from the last 7 days, gathered from 69 companies' careers sites (banks, consulting, FMCG, pharma, tech, Indian startups). Filters: search, track (MBA / Engineering), role family (Business Analyst, Product, Consulting, Finance, …), sector, company, level, "asks for MBA / PGDM". Every row has the careers-page link and a **Publish** button.
  - **Candidate jobs page** (`/board/{token}`, public): only the published openings, each with **Apply** (the company's careers page) and the full description. The heading can be changed; the link is copied from the Openings page.
  - **Opening page:** description, Publish, Apply, and **Add to Jobs**, which makes it a normal job so resumes can be scored against it.
  - **Config:** `backend/app/openings/companies.toml` (companies) and `roles.toml` (role / level / MBA rules). Commands: `make openings`, `make openings-check`, `make openings-rederive`.
  - **Timings:** each sync and each company's fetch is stored; `make timings` has three new sections.
- **Why:** an MBA college demo: the placement team curates live openings for students. Free sources only ([ADR-0012](adr/0012-job-openings.md)).
- **Decided:** careers-site APIs instead of job boards (no free LinkedIn / Naukri API); rules instead of an LLM for sorting; 7-day window; publish is per account, openings are shared.
- **Checked against live data:**
  - **Sources:** probed ~400 company / ATS combinations to choose the 69, all of which returned India openings. First sync: 1,873 openings, 0 failures, 348 requests, 218 s. Second sync (with descriptions): 1,879 seen, 59 new, 1,765 requests, 884 s.
  - **Found by checking, and fixed:**
    - Accenture's Workday list is not newest first.
    - Amazon's "recent" sort is only rough.
    - Workday sends HTTP 429 when many tenants are hit at once, and returns HTML without `Accept: application/json`.
    - Air India's feed never names the country.
    - PwC titles use `_` as spaces.
    - AVP was counted as Leadership.
    - "IN" matched US Indiana.
    - Phone header overflow with the new nav item.
  - **Tests:** 388 backend (11 connector tests, 37 classifier / config tests, 5 API tests) and 46 frontend pass.
  - **Browser:** headless-Chromium walk-through: filters, publish, the opening page and the public page; no console errors; no horizontal scroll at 390 px on the Openings, opening, Jobs and Search pages.
- **Open:**
  - **Coverage:** McKinsey / BCG / Bain / Goldman / Google / Microsoft (own sites) and Naukri-only employers would need a paid aggregator.
  - **Entry-level data:** campus roles are few in live openings (31 intern / entry of 1,930).
  - **Database names:** the tables are still `opening_boards` / `opening_shares` while the UI says "publish".

### 2026-11-26 · What candidates may see: content rules, approval, hide, report (`960388d`)
- **What:**
  - **Content rules** for every video and headline ([ADR-0010](adr/0010-prep-content-safety.md)). They drop:
    - age-restricted, private, non-embeddable, live and region-blocked videos
    - videos outside the allowed categories
    - Shorts and over-long videos
    - videos with fewer than 1,000 views, or older than 4 years
    - adult or profane words, misleading promises (leaked questions, guaranteed jobs, cheating) and clickbait
    - videos whose title doesn't name the skill or role, or isn't about interviews
  - **Audit trail:** each drop is logged with its reason, and `make timings` counts them.
  - **Recruiter in charge:** packs must be approved before candidates see them (on by default). The recruiter can hide any item for every candidate, and candidates can report an item, which they then never see again.
  - **Quota:** YouTube is counted as Google now documents it: a search costs 1 unit from a separate 100-a-day bucket. A daily search budget stops before Google refuses.
  - **Migration:** 0011.
- **Why:** you asked how we make sure there's no vague, random, misleading or vulgar content. YouTube's strict safe search alone only "tries"; the docs say so.
- **Found while building:**
  - With details unavailable, unchecked videos used to be shown; now none are.
  - A video found by several searches was checked against the wrong search's title (the test fakes exposed it).
  - A reported item came back for the candidate on another device; it's now hidden by the server.
- **Checked:**
  - 335 backend + 43 frontend tests pass.
  - Real browser: the full approve / hide / report walk-through passes, with no page errors and no horizontal scroll at 390 px. Screenshots are in `var/screenshots/prep-review/`.
  - All test data was removed afterwards.
- **Open:** the rules haven't seen real YouTube results yet, because the key is refused ("quota exceeded"). Once it works, review "dropped (youtube)" in `make timings`.

### 2026-11-26 · YouTube credits: each search is paid for once, kept for good (`960388d`)
- **What:**
  - A search already answered is reused with no expiry. It used to expire after 7 days (videos) or 1 day (news).
  - Refresh now really asks YouTube and Google News again (`prep_fetches.fresh`, migration 0010). If a refreshed search fails, the pack keeps what that search found before, with the note "videos found before are shown".
  - Tests can no longer read the real key from `.env`.
  - `YOUTUBE_API_KEY` is set in the local `.env`.
- **Why:** you asked that the same JD never spends API credits again for different candidates or logins, only when the JD changes or someone explicitly asks for the latest.
- **Audit of every path that can call YouTube:**

  | Path | Calls YouTube? |
  |---|---|
  | Candidate portal | Never |
  | Recruiter's prep tab and drill-down | Never |
  | JD first read | Once per new search |
  | Same JD in another account | 0 calls (the reading and the searches are both reused) |
  | Company change | Company news only |
  | Refresh | Asks again; once per 6 h per job |

- **Before this change:**
  - stored searches expired, so a later gathering searched again
  - Refresh reused results under 7 days old, so it didn't get the latest
  - a Refresh during a used-up quota replaced the videos with none
- **Checked:** three new integration tests count every outbound call.
  - five portal visits plus the recruiter views: 0 calls
  - the same JD from another account, with the stored searches made 60 days old: 0 YouTube units
  - Refresh: 5 YouTube calls (401 units); Refresh again with YouTube answering "quota exceeded": the videos stay, with the note
  - 283 backend tests pass
- **Key status:** Google accepts the key (the YouTube Data API is enabled) but answered `quotaExceeded` to a 1-unit call at 00:09 Pacific, just after the daily reset, and this app hadn't used it. The project's quota needs checking in Google Cloud (APIs & Services → YouTube Data API v3 → Quotas).

### 2026-11-24 · Candidate prep portal and engagement drill-down (`960388d`)
- **What:**
  - **Link:** each application can get a private prep link, made on the candidate page. It's shown once, works for 30 days, can be replaced or turned off, and only its hash is stored.
  - **Candidate page:** `/prep/:token`, no sign-in. It shows the job's news and videos, plays videos inside the page, and says that activity is shared with the hiring team.
  - **What's recorded:**
    - time active on the page
    - time per section
    - every click
    - articles opened, with the time away from the page
    - video play, pause and end, seconds watched and the furthest point
  - **Drill-down:**
    - **Job (Interview prep tab):** totals, each candidate's activity, most-watched and most-read items
    - **Candidate list:** a prep line under each candidate and "Sort by prep activity"
    - **Candidate page:** sections, videos, articles and a timeline of each visit
  - **Migration:** 0009 (`prep_invites`, `prep_visits`, `prep_events`).
  - **Endpoints:**
    - `GET /portal/{token}`
    - `POST /portal/{token}/events`
    - `POST/DELETE /jobs/{id}/candidates/{jc}/invite`
    - `GET /jobs/{id}/candidates/{jc}/engagement`
    - `GET /jobs/{id}/engagement`
- **Why:** you asked to track every click, video and time spent at the level of each candidate's application, with a drill-down. You chose: build the portal now, play videos inside the page, three drill-down levels, and a visible notice. Decisions: [ADR-0009](adr/0009-candidate-prep-portal-and-engagement.md).
- **Checked with real data:** headless Chromium 131 walked the real app (Vite and the API) on the demo DevOps job. One public YouTube video was added to the pack for the test and removed afterwards, along with all the test activity. Screenshots are in `var/screenshots/prep-engagement/`.

  | Check | Result |
  |---|---|
  | Link scanners | Fetching the link recorded nothing |
  | Notice and recruiter controls | The notice showed; "Not this company?" was absent |
  | Search engines | The page carries `noindex` |
  | Articles | The open and the 7 s away were both recorded |
  | Video | The embedded player played. It recorded 38 s watched (6 % of 10:35), matching the run |
  | Phone | No horizontal scroll at 390 px |

- **Found and fixed while checking:**
  - Video thumbnails collapsed to nothing in the portal, because a `<button>` doesn't stretch in a grid.
  - Section time gave everything to the card under the middle of the screen (a short page fits on one screen). It now follows the playing video, then the mouse, then the middle of the screen.
  - The engagement card sat below the long pack; it now comes first on the tab.
  - The portal reused the recruiter's pack shape with fields blanked. A key-inspection test caught it, and the portal now has its own schema.
- **Tests:**
  - **Backend:** the full chain to all three drill-down levels.
    - forged item ids are dropped
    - retried reports count once
    - a device clock a year ahead is re-based
    - over-long times are clamped
    - links can be replaced, revoked and expire
    - links and sign-in aren't interchangeable
    - another account can't see the data
  - **Frontend:** the tracker (idle cut-off, hidden page, article round-trip, labels, one play per play, failed reports retried with the same ids).
- **Coordination:** another Claude Code session was working on interview prep at the same time. It handed over the portal (its Phase 2) and its constraints: hashed tokens, no scores in the portal, and no recruiter controls in the portal.
- **Open:**
  - real videos need `YOUTUBE_API_KEY`
  - no email sending of the link yet
  - no rate limit on the report endpoint
  - no retention limit on events
  - the notice wording needs a privacy review per region

### 2026-11-24 · Interview prep: "About the company" (profile, finances, key results) (`960388d`)
- **What:** the Interview prep tab gains an "About {company}" section with:
  - what the company does (Wikipedia's lead paragraph)
  - industry, founded year, HQ, CEO and employees
  - revenue and net income, each with its year
  - stock ticker and exchange, and the website
  - the company's **key results** in the news, under three themes: Finances & funding, Launches & products, Leadership & strategy
- **Also:**
  - The recruiter can hide a wrongly matched profile ("Not this company? Hide").
  - Profiles are cached per company (`company_profiles`, migration 0007).
  - `make timings` shows `company_ms` and profile outcomes.
  - `PATCH /jobs/{id}` now changes only the fields sent.
- **Why:** you asked for current info, finances and major KRs so a candidate can learn about the company. "KRs" was read as key results and milestones in the news, not internal OKRs. Decisions: [ADR-0008 §8–9](adr/0008-interview-prep-packs.md).
- **Checked with real data:**
  - Salesforce: revenue of US$37.9B and net income of US$6.2B (both 2024), ticker CRM, CEO Marc Benioff. Every theme showed real key results (Q2 results, the Cresta acquisition, product launches).
  - Stripe: a private company, so no finances, but HQ, CEO and employees (as of 2022).
  - The fictional demo company "Pinecrest Schools" correctly got **no** profile (a real school with the same name exists).
  - "Snowflake" is found only through the "Snowflake Inc" retry.
  - Wikidata answered 429 at once to an unidentified client. The fix is spaced requests (about 20 s per new company, in parallel with news) plus the optional `WIKIMEDIA_CONTACT`.
  - Google News 429'd partway through one gathering; it was shown as a note and the rest of the pack stayed.
  - Screenshots 06, 07, 07b and 09b were added to `var/screenshots/interview-prep/`.
- **Tests:**
  - Backend: matching, rules, parsing (latest dated value, deprecated rank dropped), Retry-After and the contact in the User-Agent, the profile cache across jobs, and hide/show.
  - Frontend: profile, themes, hide/show, money formatting.
- **Open:**
  - Set `WIKIMEDIA_CONTACT` (a URL or an email you choose) for the higher rate limit.
  - An LLM re-rank could also pick the most interview-relevant result per theme.

### 2026-11-24 · Interview prep packs, Phase 1: news and YouTube for each job (`960388d`)
- **What:**
  - A new "Interview prep" tab on every job shows recent news about the company, YouTube interview-question videos for the role and its key skills, and recent news on those skills.
  - Packs are gathered in the background (`prep_fetches` queue, lowest priority) from Google News RSS and the YouTube Data API.
  - The recruiter can set or edit the company and industry. `jd_parse.v4` prefills them.
  - Refresh is allowed once every 6 hours per job.
  - `make timings` gains two sections: "Interview-prep packs" and "Interview-prep outcomes".
- **Why:** you asked for articles and YouTube links matched to the JD, to help candidates prepare. Plan: one pack per job, then a candidate portal (Phase 2), then focus areas for each candidate (Phase 3). Decisions and evidence: [ADR-0008](adr/0008-interview-prep-packs.md).
- **Checked with real data:**
  - All 7 demo jobs through the live pipeline: 0.2–0.5 s per gathering, with timings stored.
  - Skill-news precision went from 6 of 11 headlines on topic (55 %) to 30 of 30 in the top 3 for every topic. The rules that did it: other job skills as context, Google's relevance order, and a headline filter for everyday words.
  - Company news for a real company (Stripe) was on topic. The demo companies are fictional, so they return nothing.
  - Google News answered 429 after about 20 quick searches. It is now handled as a note.
  - Screenshots of every flow are in `var/screenshots/interview-prep/` (desktop and 390 px; no console errors, no sideways scroll). They found two misleading texts, both fixed: stale notes while a pack is replaced, and a wrong reason on the empty state.
- **Tests:** 238 backend (new: query rules, an RSS parser on a real feed, YouTube parsing and errors, end-to-end worker and API with a fake web, refresh limit, cache reuse, every source down) and 30 frontend (5 new).
- **Also fixed:**
  - One-letter skills (C, R) were dropped as topics.
  - `Tabs` labels wrapped on phones; it gained `shortLabel`.
- **Open:**
  - **YouTube is untested live.** Add `YOUTUBE_API_KEY` (Google Cloud: enable "YouTube Data API v3", then create an API key), then check video quality and that the recorded `yt_units` match the Cloud Console.
  - `jd_parse.v4` company extraction has not run on a real model yet.
  - A Google News terms review before production.
  - An LLM re-rank to replace the `AMBIGUOUS_TERMS` list.
  - Phase 2 (candidate portal, invite links) and Phase 3 (focus areas for each candidate).

### 2026-11-20 · Score display toggle: numbers or fit labels
- **What:** a "Score | Fit" switch in the header. **Fit** replaces every score number with words, so the app can be shown to a client without numbers; **Score** is the previous behaviour. The choice is remembered per browser (localStorage) and applies everywhere at once:
  - Scorecard: the big ring shows "Strong fit" / "Possible fit" / "Weak fit" / "Not eligible" (drawn full, so its length doesn't hint at the number); the eyebrow reads "Match" and the duplicate verdict badge is dropped.
  - Lists (job candidates, jobs grid): the small ring shows a check / minus / cross icon beside the existing verdict badge.
  - Job page: "Best score 92" becomes "Best fit Strong fit". Search: "On: DevOps Engineer · 92" becomes "· Strong fit" (the API now returns `verdict` on each job ref).
  - Scoring details: the Points column, per-criterion "earned / weight" on phones and "+N points" in the overlap note are hidden; grades and reasoning stay.
- **Labels come from the backend verdict** (only it knows "Not eligible", whose score is capped at 49); the score band (75 / 50, same as the backend) is the fallback. All in `src/components/score/` (`useScoreDisplay`, `fitLabel`, `ScoreRing verdict=`).
- **Not hidden:** search's keyword "% match" (term coverage, not the score), counts like "Must-haves 1 / 5", and the dev-only Debug tab.
- **Why:** you wanted to show results to clients with or without numbers, switchable from the UI.
- **Checked:** live search API returns verdicts for every scored ref (older runs get one derived from the score). A headless-Chromium walk (demo account) clicked the header switch and opened jobs, a job, two candidates (Scoring details open) and search in both modes at 1280 px and 390 px: in Fit mode no ring, stat, link or table shows a score, points or "+N points"; no horizontal scroll; the choice survives a reload.
- **Tests:** 8 new frontend tests (fit labels and thresholds, toggle and persistence, a real demo run's scorecard in both modes); 25 frontend tests, lint and types pass; backend search test and ruff pass.

### 2026-11-19 · Negative cases: JD parsing, resume parsing, prompts, scoring
- **What:** each suspected failure was first reproduced with a probe against the real code, then fixed, then locked in by a test (`tests/unit/test_negative_cases.py`, 35 tests).
  - **Resume/JD extraction:** PDF text over 60,000 characters is now `PDF_TOO_LARGE` (a dense 20-page PDF gave 522k characters, about 130k tokens per LLM call; the largest real document is 6.2k). A text layer that is still more than 25% junk after the fallback is `PDF_UNREADABLE` ("broken_text_layer") instead of being graded. pdfplumber's `(cid:N)` placeholders now count as junk, where before they made a broken fallback look clean. Valid PDFs with bytes before `%PDF-` (BOM, CRLF; the spec allows 1024 bytes) were rejected as "not a PDF" and are now accepted. Invisible format characters are stripped: Unicode tag characters (which can hide instructions from a person but not from an LLM), bidi overrides, BOM and zero-width spaces (`Py​thon` used to become `Py thon`). Zero-width joiners are kept for Indic scripts.
  - **Prompts:** a resume containing `</resume>` could close the prompt's resume block and write text the model reads as ours (same for `</job_description>`). Such tags are now defused with look-alike brackets; normal text stays byte-identical, so prompt hashes and the cache are unchanged. Phrases addressed to the grader ("ignore previous instructions", "rate this candidate as ...") add a `possible_prompt_injection` run warning. **jd_parse.v3:** text that isn't a JD (a resume, a cover letter) gets no criteria, so it fails with RUBRIC_EMPTY instead of producing an invented rubric. Knockouts are allowed only on must_have / must_avoid.
  - **JD parsing:** criterion-key slips (`c_Python-APIs`, `python_apis`, over 62 characters) are normalised instead of failing validation; the LLM never sees the key pattern. Over-long titles and names are clipped. Before, each slip cost a repair call, and in manual mode another prompt to answer. Duplicate-key renaming could produce a second duplicate (`c_x, c_x, c_x_2` → `c_x, c_x_2, c_x_2`), which scoring then double-counted (score 100). It now takes the next free suffix. A knockout the model put on a non-required criterion is cleared, with a warning.
  - **Evaluation:** a knockout the model never graded used to be filled in as Fail, which made the candidate "Not eligible" for a reason nobody gave. It now becomes a screening question (see the silent-knockout rule below); other ungraded criteria still count as Fail with a warning, per the plan. An avoid-criterion graded "trait evidenced" but "Full Pass" gets an `avoid_grade_contradiction` warning. It is not forced, because it's unclear which half the model got wrong.
  - **Scoring engine 1.3.0** ([scoring-spec.md](scoring-spec.md)): "no evidence, no credit" now applies to preferred and nice-to-have, not only must-have. A silent may_avoid passes, as must_avoid already did. A knockout counts only on must_have / must_avoid. A knockout must-have the resume is silent on is a screening question, left out of the score, not "Not eligible"; only a resume that contradicts it or falls short of it makes the candidate ineligible (your call, 2026-11-20). Duplicate keys raise instead of double-counting.
  - **LLM answers:** JSON is found inside fences and surrounding prose ("Here is the JSON: {...}"), and a leading BOM is ignored. Manual mode waits for an answer file to stop growing before reading it, because a half-written file was read as invalid output and triggered a needless repair prompt. An answer file removed while being read leaves the call pending instead of crashing the run.
  - **PII:** a labelled name wrapped over two lines ("Name: Amara" / "Petrov", seen on cv_042) is now redacted, where before it went to the model unredacted. It is joined only when the "Name:" label makes it certain (ADR-0007); an unlabelled "Austin" / "Texas" is left alone. The candidate list's name and headline use the same rule.
  - **UI:** run warnings show as recruiter sentences (e.g. "This resume contains text addressed to an AI grader…") instead of raw codes.
- **Why:** you asked for every negative case in JD parsing, resume parsing, scoring and prompts to be found, tested and fixed.
- **Checked against real data (read-only):**
  - All 32 stored runs scored with engine 1.2.0 replay to identical scores and verdicts under 1.3.0. The 9 that differ were scored by 1.0/1.1 (2-decimal rounding). No stored run had a silent knockout fail: all 8 knockout grades were already screening items.
  - All 175 stored rubric `source_excerpt`s appear verbatim in their JDs (no invented criteria, so no check needed). All 47 candidates keep the same display name and headline. The one resume with a wrapped name is now redacted.
  - Stored rubrics (14) re-validate with unchanged keys. Among the 3 stored knockouts, all are on must_have.
  - Across 509 stored texts: junk 0, no `(cid:)`, no format characters, and none changed by the new normalisation or tag fencing. The injection detector flags exactly the 10 planted stress-test injections, with 0 false positives. The planted resume's original run scored 25 (Weak fit, 1/14 passed), so the prompt already resisted it; now it is also flagged.
- **Tests:** 210 backend (43 new) and 17 frontend tests pass; lint and types pass.
- **Not covered:** the prompts were checked with the fake LLM and stored data, not a live model.

### 2026-11-19 · Back links return to where you came from
- **What:**
  - Every inner page's back link now returns to the page you opened it from, with the right label: "← Search results" (with your search, ticks and scroll position kept), "← Backend Engineer", "← All jobs", "← Kofi Sutherland". Opened directly (pasted URL, new tab), it falls back to the natural parent page. When the page you came from is the previous history entry, the back link steps back in history, so the browser's own Back doesn't then bounce between the two pages. This is the new shared `BackLink` component plus `useFromHere()`.
  - Scroll: new pages open at the top, and Back restores where you were (`ScrollRestoration`). Before, clicking a candidate low in a list opened their page scrolled halfway down.
  - The job page's tab is in the URL (`?tab=description`, replace), so Back from a candidate returns to the same tab and tab clicks add no history entries.
  - Creating a job replaces the "New job" form in history, and deleting one replaces the job page. Browser Back no longer reopens an empty form or a "Job not found" page. Sign-out replaces the page too.
  - Candidate page: "‹ 2 of 8 ›" previous/next (and ← → keys) steps through the job's candidates without going back to the list. Neighbours are preloaded, the current candidate stays on screen (dimmed) while the next one loads, and stepping adds no history, so one Back returns to the list. When opened from Search, it also shows "Scored for <job>".
  - Search: people you've ticked are kept (this tab only) when you open a job or candidate and come back. A new search still starts with nothing ticked. The back link to the job you came from survives new searches.
- **Why:** you reported that back links went to the wrong pages. The candidate page always went to its job, even when opened from Search. The job page always said "All jobs". Scroll position, the tab and ticks were lost.
- **Checked:** typecheck, lint and 17 frontend tests pass (3 new `BackLink` tests). A headless Chromium script clicked through 52 paths on the running app with the demo account, at phone width, and all passed. It covered: jobs grid → job → candidate and back, with scroll; tabs with browser Back and Forward; the pager by buttons and keys; job → Search → searches → back; search result → candidate → "Scored for" job → back → back; ticks kept; pasted deep links; a missing candidate; ctrl-click opening a new tab; arrow keys inside text boxes; sign-in returning to a deep link. Not run: creating, deleting or adding to a job (they start real scoring). Those changes are one-line `replace` navigations.

### 2026-11-19 · Mobile layout pass
- **What:** cards use 16 px padding on phones (24 px from `sm`), so content gets about 30 px more width at 390 px. Fields (`Input`, `Textarea`, `Select`) are 16 px text and 40 px tall on phones, so iOS Safari no longer zooms in when you tap one. The scorecard summary puts the score ring beside the title on phones. The job stats fit in one row. The Search page's bottom bar is two tidy rows on phones ("N selected · Clear", then job picker and Add) and keeps clear of the iPhone home bar.
- **Why:** you reported that the mobile view did not look good. At 390 px, nested padding squeezed text into narrow columns, the bottom bar wrapped unevenly and covered the list, and the score summary used most of the first screen.
- **Checked:** typecheck, lint and 14 frontend tests pass. Headless Chromium screenshots at 390 px of every page (login, jobs, new job, job + both tabs, candidate, search, search results, bottom bar with a selection) show no horizontal overflow. 1280 px screenshots of the candidate and search pages are unchanged in layout.

### 2026-11-19 · Search page: pick candidates without searching first
- **What:** on the Search page, "Everyone in your database" rows now have checkboxes, so you can add people to the chosen job without typing a search. The page shows numbered steps (1 choose job, 2 search (optional), 3 tick people). Rows already on the chosen job show "Already on this job" instead of a checkbox, in both lists. If no job is chosen, the bottom bar has a job picker. A new shared `CheckRow` component lets you tick a row by clicking anywhere on it.
- **Why:** you reported that a job was selected but candidates couldn't be. Coming from a job's "Find in database", the page listed everyone as plain rows that couldn't be ticked; only search results could.
- **Checked:** typecheck, lint and 14 frontend tests pass. Against the demo account's live API (47 candidates, 6 jobs), every job's candidate IDs match the database list, so the "Already on this job" marker lines up. The running dev server compiles the new page. Not clicked through in a browser.

### 2026-11-19 · Every stage records its time; `make timings`
- **What:** each stage stores how long it took, next to the work it measures (migration **0005**):

  | Stage | Stored in |
  |---|---|
  | Text extraction (PDF or pasted text) | `documents.extraction_ms` |
  | JD parse (model + repair + validation) | `rubrics.parse_ms`; `jobs.parse_queued_at / parse_started_at / parse_finished_at` |
  | Resume scoring, per step (extract, JD parse, redact, evaluate, score, save, total), failed runs included | `scoring_runs.timings` (JSON) and `latency_ms` |
  | Queue: wait for a worker, scoring time, attempts (reset on retry) | `job_candidates.queued_at / started_at / finished_at / attempts` |
  | Every model call | `llm_calls.latency_ms` (manual mode: prompt written → answer file appeared; cache hits: real lookup time) |
  | Every search: query (first 2,000 chars), terms, database size, hits, top match, duration | `search_events` |

  `make timings [days=30]` prints p50 / p95 / max per stage, the slowest extractions and searches, failed runs by reason and retries.
- **Why:** you asked to store the time of everything (extraction, JD parsing, each resume's scoring, search) so you can act on it.
- **Found while doing it:**
  - **All 49 model calls had `latency_ms = 0`:** manual mode hard-coded it. Now real; the old zeros became NULL (unknown, not instant).
  - **Failed runs stored no time:** now they keep the time spent up to the failure.
  - **8 runs stuck in `evaluating` forever:** a worker cancelled mid-run handed its queue row back but never closed the run. Now closed as `CANCELLED`; the 8 old ones were closed as `ABANDONED` by the migration.
  - New `job_candidates` / `jobs` timestamp columns are backfilled from `created_at`; a plain column default would have stamped old rows with the migration time.
- **Checked:** 3 new tests (every stage stored on a full job → score → search flow; a failed run keeps its timings; manual latency = 42.5 s from file times, and a cancelled worker closes its run). Real data through the running app: a new Sales job with 4 new resumes and 5 searches. Extraction is 2–5 ms per one-page PDF; JD parse took 23 s and scoring about 36 s each, both almost all model wait (manual mode = my answer time); with 3 workers the 4th resume waited 59 s in the queue; a pasted-JD search (89 terms) took 331 ms against 18–38 ms for keyword searches; 1 of 5 searches found nothing.
- **Open:** a UI or admin view of these numbers (needs admin auth, PLAN 6.1); alerting on p95 (PLAN 6.7).

### 2026-11-19 · Accounts, Jobs workspace, candidate search, demo account
- **What:** plan in [plan-jobs-and-search.md](plan-jobs-and-search.md).
  - **Accounts:** email + password sign-in, server-side sessions in Postgres (httpOnly cookie, only the token's SHA-256 stored, stdlib `scrypt` passwords). Every API call except health/auth needs a session; each account sees only its own data (another account gets 404).
  - **Jobs:** cards that persist; new job with a live preview (the PDF itself or the pasted text); job page with Candidates / Job description tabs (requirements read from the JD next to the original); multi-resume upload with per-file errors; candidate page with the scorecard next to the resume; remove candidate, delete job, retry.
  - **Background scoring with Postgres as the queue:** rows claimed with `FOR UPDATE SKIP LOCKED` by 3 worker coroutines in the API process; stale claims are re-queued; on shutdown a worker hands its row back at once. Manual mode waits up to 15 min per answer in workers. The UI polls only while something is in progress.
  - **Search:** Postgres full-text search over each account's resumes (generated `tsvector` + GIN). OR-query of the terms, ranked by IDF-weighted share of terms matched; shows matched / missing terms and a highlighted snippet; select results and add them to a job, where they are scored; "Use job's requirements" turns a job into a query; resumes can be uploaded straight to the database.
  - **Demo account:** `make demo` (synthetic `eval/stress` corpus; no real people).
  - **Removed:** the one-shot Score page, History page and `/score`, `/jds`, `/runs` list endpoints (jobs replace them). Migration **0004**.
- **Why:** you asked for a production-like product with a demo account: JDs kept as cards, many candidates per JD with details, and a search that finds the closest resumes and scores them against a job.
- **Decisions:** Postgres sessions over JWT (revocable, no dependency); ownership only on the new tables so documents/rubrics stay deduplicated and cached; Postgres queue over Redis (durable, no new infra; the claim logic moves to Arq later); full-text search over embeddings (no embedding API or key, works in manual mode, explainable "matches 6 of 8 terms").
- **Found and fixed while testing (real browser + real data):**
  - **Search ranked everyone 100 %:** the "matched terms" subquery wasn't correlated, so it compared the query with *all* resumes' words. The Backend job's requirements put a Data Engineer first. Fixed (`.correlate`), with a test that fails on the old code; Ruby Castellanos (scored 97) is now first.
  - **Restart left work stuck for 20 min:** a dev reload (or a deploy) cancelled workers mid-task. Now the claim is handed back on cancel; regression test, and seen live (`claim_released`).
  - **Provisional job title was job-board noise** ("Promoted · Easy Apply · 213 applicants…"): 19 of the corpus's pasted JDs start that way. Now skips portal noise and trims run-on first lines.
  - **Seed skipped two-column resumes** (15 of 104); **names wrapped by two-column PDFs** ("Name: Amara / Petrov") and **headlines cut mid-phrase** are rejoined for display.
  - **Upload loop crashed (MissingGreenlet)** after a bad PDF: `rollback()` expired the user (the ADR-0007 pitfall); now commits instead.
  - **Deleting a job refetched it (404).**
  - Test-harness issues, not app bugs: Chrome's save-password bubble swallowed a click; headless Chrome can't go below 500 px wide, so phone checks now use device emulation at a true 390 px.
- **Checked:** 164 backend tests (12 new API tests incl. account isolation, concurrent workers never taking the same row, shutdown hand-back), 14 frontend tests; Selenium: 41 desktop checks (auth, jobs, tabs, previews, uploads, search, add-to-job, remove, delete, sign-out), live update from Queued to a score without reload, and no horizontal scroll on 8 pages at 390 px. All 17 evaluations and 5 JD parses (demo + testing) were answered in this session through the real prompts; rankings are sensible (e.g. Backend: 97 / 75 / 38 / 38; DevOps: 92 / 87 / 40 / 40 / 30). One demo resume carries a prompt injection; it was ignored and scored 25.
- **Open:** PII redaction still misses names wrapped over two lines by two-column PDFs (first name leaks to the model; the "certain or nothing" rule was left unchanged on purpose). Search can't tell `C++` from `C#`. Sign-up, password reset, teams/roles. Workers should move to their own process for production.

### 2026-11-18 · Manual mode without the Retry button; `make start`; PDFium crash fix (`b233c3e`)
- **What:**
  - **`make start` / `make stop` / `make pending`:** one command starts Docker, Postgres, migrations, the API and the web app, waits until each one actually responds, then opens the browser.
  - **Manual mode no longer shows an error:** the page shows "Waiting for the answer (Step 1 of 2: reading the job description / Step 2 of 2: grading the resume)" and retries by itself, for about 15 min.
  - **The server waits for the answer file:** each request waits up to 20 s (`MANUAL_LLM_WAIT_SECONDS`), so retries don't create a failed run every few seconds.
  - **`scripts/wait-pending.sh`** lets a Claude Code session notice new prompts and answer them.
  - **PDFium extraction is serialised with a lock.**
- **Why:**
  - You keep manual mode and found the Retry error confusing.
  - A new concurrency test showed PDFium segfaults when two uploads extract at the same time. PDFium is not thread-safe, so in production that would crash the whole API process.
- **Checked:**
  - Backend: 156 tests, 3 runs in a row. The new thread test segfaults 3/3 on the old extractor.
  - Frontend: 17 tests.
  - Live: a new score waited 20 s and then returned pending for `jd_parse`; `make start` was ready in 5 s; stop and start worked.

### 2026-11-17 · Fixes from the stress test (`b233c3e`)
- **What:** fixed everything the stress test found, plus three more problems found while fixing and re-testing. Full reasoning: [ADR-0007](adr/0007-stress-test-fixes.md).
  - **No DB transaction during LLM calls:** concurrent new JDs no longer starve the pool.
  - **Per-JD lock and savepoint:** one parse per JD, no unique-constraint crash.
  - **Savepoints on document insert:** a concurrent upload of the same file no longer crashes.
  - **Unique temp files in local storage.**
  - **PII "certain or nothing":** fixes dates, Ruby/Sydney/Austin, title-as-name, Unicode names and emails, and spaced amounts.
  - **`evaluate.v3`** puts today's date in the prompt.
  - **One Anthropic client per process,** and migration **0003** adds `llm_calls.cache_write_tokens`.
  - **Passed avoid-criteria are no longer listed as strengths.**
  - **Skima scrubber:** a patch and spec are in `eval/stress/skima_patch/`, not applied.
- **Why:** you asked for the simplest justifiable fixes, with the decisions remembered. Each fix is the smallest change that removes the failure; no new infrastructure was added.
- **Checked:**
  - Backend: 154 tests (25 new); ruff, format and mypy clean.
  - The concurrency tests fail or hang against the old code.
  - Concurrency on the default pool: 80/80 requests succeed (before: 15 → 0).
  - Same JD in parallel: 5/5 succeed with 1 parse (before: 1/5 and 5 parses).
  - Full scale: 1,560/1,560 pairs completed; the old failing pool-5 setup now gives 312/312 (before: 72/312).
  - PII: 0/104 resumes wrong (before: 16).
  - Session-graded sample: the right candidate is ranked first in 13/13 roles.
  - Summary and recruiter review: [eval/stress/FINAL_SUMMARY.md](../eval/stress/FINAL_SUMMARY.md).
- **Open:**
  - A real Haiku run (needs an API key).
  - The recruiter UI recommendations in FINAL_SUMMARY §4.
  - Applying the Skima patch.
  - Commit.

### 2026-11-17 · Stress test suite and code review (`b233c3e`)
- **What:** `eval/stress/` includes:
  - a deterministic corpus generator: 104 JDs and 104 resume PDFs across tech, non-tech, manager, MBA, design and teaching roles, with edge cases
  - a harness that runs the real `ScoringService` against an isolated `jdscorer_stress` database
  - a concurrency probe
  - a report builder

  Findings are in [eval/stress/REPORT.md](../eval/stress/REPORT.md).
- **Why:** you asked for a full review and a stress test across many role types, with repeated runs.
- **Checked:**
  - 5 full-scale runs (312 pairs each) with an offline keyword stand-in for the model: 1,560/1,560 completed, and every replay was identical.
  - A 36-pair sample run through the real prompts via `manual/claude-session`.
  - 129 backend tests still pass.
- **Found:**
  - DB pool starvation: 15 concurrent first-time requests all fail.
  - A same-JD race: `IntegrityError` on `uq_rubrics_jd_document_id_version`.
  - 6 PII redaction bugs (dotted dates become `[PHONE]`; first names that are also skills or places, such as Ruby or Sydney, are erased; accented names leak; job titles get taken as names). 16 of 104 resumes are affected.
  - The evaluate prompt has no current date.
- **Open:**
  - No real Haiku run yet, because there is no API key, so model run-to-run variance is unmeasured. The commands are in the report.
  - None of the bugs above are fixed yet.

### 2026-11-14 · Client-ready polish (`2e68454`)
- **What:** Inter font, a logo mark, drag-and-drop upload areas, an honest "Analysing the match" state, and a "How it works" strip. The result became a scorecard: a summary with counts, Strengths / Concerns, Questions for the screening call, and requirements grouped by type with colour-coded rating icons. Points, weights and run id moved into a collapsed "Scoring details". The API status shows only when the service is down.
- **Why:** to make the app demoable to clients. The patterns follow hiring scorecards (key takeaways, strengths / concerns, per-attribute colour-coded ratings with evidence, questions for the next round) and clean SaaS UIs (whitespace, one accent colour, Inter). Sources are listed in [design-system.md](design-system.md).
- **Checked:** real-browser screenshots at 1280 px and 390 px of every state. The review caught and fixed three issues: mismatched must-have counts (3/4 vs 3 of 5), red flags reading "0 of 1 met", and the summary sentence repeated as a strength.

### 2026-11-14 · History page and the "Paper & Ink" design system (`eb88aa4`)
- **What:** `GET /api/v1/jds` and `GET /api/v1/runs?jd_document_id=`; a History page grouped by JD; past runs open at `/runs/:id`. Added the theme tokens and shared components, documented in [design-system.md](design-system.md).
- **Why:** you asked to see previous scores per JD, and for a simple, elegant, reusable UI. A single token file plus shared components means a restyle touches one file.
- **Decisions:** replays and failed runs are excluded from History. Runs from before verdicts existed get their tier derived from the score. Cost is never in user-facing responses.

### 2026-11-14 · Mobile-friendly UI (`aa517d4`) and devtools behind a flag (`53667e4`)
- **What:** criteria show as stacked cards on phones, the header fits on one line, and the main button is full width. The TanStack Query devtools button appears only with `VITE_SHOW_QUERY_DEVTOOLS=true`.
- **Why:** phone screenshots showed a broken five-column table. The devtools button confused a non-developer.
- **How checked:** headless Chromium via Playwright. The system libraries it needs were unpacked with `apt-get download` into a scratch folder, because installing them needs root. A "locale" page error found along the way came from the test browser's `en-US@posix` language setting, not from the app.

### 2026-11-14 · Whole-number scores, engine 1.2.0; cost off the page (`577199a`)
- **What:** the final score rounds half up to an integer; the breakdown keeps every exact value. LLM cost, JD-parse share and model were removed from the score page.
- **Why:** you asked for integer scores and said cost is admin data. Rounding happens in the engine, not just the display, so the API, CLI, UI and verdict all agree.
- **Open:** the API still returns cost. Hiding it properly needs admin endpoints with authentication (Phase 6).

### 2026-11-14 · Scoring engine 1.1.0 and prompts v2 (`6fe383c`)
- **What:**
  - **Screening items:** `verify_in_screening` criteria the resume is silent on become "Unknown". They are excluded from the score and listed as screening questions.
  - **Groups:** criteria sharing a `group` lose only their single biggest miss.
  - **Knock-outs:** failed knock-outs cap the score at 49 with the verdict "Not eligible".
  - **Penalty:** the flat −30 penalty is now opt-in.
  - **Verdict tiers:** Strong ≥ 75, Possible ≥ 50, Weak below.
  - **Prompts v2:** must-haves limited to the essentials; partial credit for transferable evidence; about 10 % tolerance on years.
- **Why:** a real Rails JD scored a strong-but-off-domain resume at 17.86. One domain gap was counted five or six times, relocation was failed because resumes rarely mention it, and the −30 penalty dominated. Real screening separates knock-outs, weighted skills and things you simply ask about. Details are in [scoring-spec.md](scoring-spec.md).
- **Re-test (all hand-checked):**

  | Case | Before | After |
  |---|---|---|
  | Backend JD × single-column resume | 90.88 | 90.88 |
  | Backend JD × two-column resume | 55.20 | 59.22 |
  | Data Platform JD (pasted) × two-column | 81.76 | 88.80 |
  | Rails JD × real resume | 17.86 | 59.00 (Possible fit) |

- **Caveat:** Claude Code both wrote these rules and graded the re-test. Grades were changed only where a new rule applied, and prompt examples were made neutral (not taken from the test case). Real calibration still needs Haiku and recruiter-expected scores.

### 2026-11-14 · Paste the JD as text (`175d37e`)
- **What:** `/score` takes either a `jd` PDF or `jd_text` (200+ characters). Pasted text is normalised like PDF text and deduplicated by content. The UI has a PDF / Paste text toggle.
- **Why:** JDs are usually copied from job portals. A realistic paste (bullets, tabs, "Apply now", salary banner) produced a clean rubric that ignored the page noise.

### 2026-11-14 · Score page and scoring API (`1934c63`)
- **What:** `POST /api/v1/score` and `GET /api/v1/runs/{id}`; an upload form and result view. Failed runs return their `run_id`.
- **Why:** you asked to "give the JD and resume and get data" from a UI.
- **Found:** the page once showed blank in the browser. It rendered after restarting Vite with `--force` (fresh dependency bundle) and a hard refresh; the exact cause was not confirmed.

### 2026-11-14 · Keep the phone country code in redaction (`2f405ac`)
- **What:** `+44 7700 900123` becomes `[PHONE +44]`, not `[PHONE]`.
- **Why:** in a real run, redaction removed the resume's only location clue, so every location criterion failed.

### 2026-11-14 · Phase 1 core pipeline, CLI (`4b01038`)
- **What:** data model (migration 0002), PDF extraction, PII redaction, rubric and evaluation prompts (with one repair attempt), pure score math, pros and cons, an LLM client with retries, cache and a per-attempt cost ledger, the scoring service with replay, and a CLI.
- **Decisions, each from something observed:**
  - **Model id:** the plan's default `deepseek/deepseek-flash` does not exist on OpenRouter. The live price of `deepseek-v4.1-flash` also differed from the plan.
  - **LiteLLM dropped ([ADR-0006](adr/0006-direct-openrouter-client.md)):** the pinned version crashed on every structured-output call (an undeclared `mcp` import), downloaded data on import, and added about 50 dependencies.
  - **pypdfium2 first, pdfplumber as fallback:** pdfplumber interleaved the columns of a two-column resume.
  - **PII name detection:** it skips title lines. "Senior Software Engineer" was being removed as a name.
  - **Run foreign keys nullable:** so a run exists from the first step and failures at extraction or JD-parsing are recorded (plan §4).
  - **Test database:** integration tests use a dedicated `<db>_test` database, migrated once and truncated after each test.
- **Claude instead of OpenRouter (same day):** you chose Claude Haiku 5.5. A Claude.ai subscription does not cover API use (that is billed separately in the Anthropic Console), and Haiku's price was verified on Anthropic's live pricing page.
- **Manual provider:** `manual/<name>` writes each prompt to `backend/var/manual_llm/` and waits for an answer file. Driving claude.ai chat from code was refused because it breaks Anthropic's terms. A Claude Code session answering prompts by hand is allowed, and lets the full pipeline run at $0.

### 2026-11-14 · Phase 0 green
- **What:** `make setup / format / up / migrate / check` all pass.
- **Fixes:** `CORS_ORIGINS` JSON-list parsing (a real bug), a deprecated Starlette 422 constant, and MinIO moved behind an opt-in compose profile (you wanted Postgres only).

---

## Open follow-ups

- **Real model:** run with real Haiku (add `ANTHROPIC_API_KEY`) and check that ledger cost matches the Anthropic Console.
- **PR and CI:** open a pull request for `feat/phase-1-core-pipeline` so CI runs.
- **Calibration:** collect 15–30 real JD/resume pairs with recruiter-expected scores (`eval/`, Phase 4) to tune weights and prompts.
- **Points rounding:** per-criterion points are stored at 2 dp, so the scoring-details column can differ from the score by 0.01. Fixing it needs a migration.
- **Cost in API responses:** user-facing responses still include cost; needs admin endpoints and auth (Phase 6).
- **Demo:** use `make demo` (synthetic data). Older one-shot runs remain in the database but are no longer shown anywhere.
- **Practice, next step:** grade a written practice answer against its requirement (one LLM call per answer), using the notes candidates already save ([ADR-0016](adr/0016-interview-practice.md)).
- **Semantic search:** keyword search is live; add embeddings (pgvector) behind the same endpoint if recruiters need synonym matching (React vs Vue).
