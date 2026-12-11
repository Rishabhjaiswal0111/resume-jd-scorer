# Plan: plans, limits, trials and the admin console (2026-12-11)

**Status:** Phases 0–6 built 2026-12-11 ([ADR-0018](adr/0018-institutes-plans-and-limits.md)); decisions D1–D11 accepted as recommended. Resume fixes (§6.4 #2) built the same day ([ADR-0019](adr/0019-resume-fixes.md)). Not built: Phase 7 (payments) and the weekly email (§6.4 #6). Changes found while building are in the ADR (e.g. the fit-hint calibration, refusing a new job before it is made).
**Request:** an admin dashboard to configure every client, set limits, control actions and view analytics. Decide what each student plan and institute plan includes, with limits, for paid plans and trials. Base it on how the industry builds plans, explain why ours is the best value, and update pricing to match.

---

## 1. Goal

1. **Plans that sell:** a student plan and an institute plan, each with a trial, where every feature has a clear yes / no or limit.
2. **Limits the app enforces:** a plan is data, not code. Changing a limit for one client or for a whole plan takes no deploy.
3. **One console for us (the platform admin):** see every client, change their plan or limits, extend trials, suspend, grant credits, and see usage, cost and conversion.
4. **Institutes run themselves:** the placement cell sees its own seats, usage and students, and nothing about other institutes.

---

## 2. What exists today (checked against the code and dev database, 11 Dec)

| Area | Today | What it means for this plan |
|---|---|---|
| **Clients** | **One shared workspace.** There is no institute (organisation) table. Candidates see jobs published by *any* team member; analytics, programmes and blocked prep are global | **The biggest gap.** Two institutes can't be sold until data is split by institute (Phase 1) |
| **Roles** | `admin` (also starts openings syncs for everyone), `recruiter`, `candidate` (`users.role`) | `admin` becomes the **platform admin** (us). Institutes need their own **institute admin** role |
| **Sign-up** | Candidates sign up themselves. No email check and no rate limits | A free trial could be claimed again and again with new emails. Needs email OTP before trials open |
| **Ledgers we can reuse** | `llm_calls` (every model call, cost), `api_calls` (every outside call), `jsearch_calls` (credits held before the call, refunded when refused) | The usage ledger copies the JSearch pattern: **hold → charge or refund** |
| **Background work** | Worker with an upkeep loop every 5 min | Trial expiry and monthly resets run there |

**Measured cost per action** (dev data, 11 Dec). Manual mode stores no token counts, so tokens are estimated from the stored prompt and answer files at 4 characters a token, priced at the Haiku 5.5 rate in `model_prices`:

| Action | Calls measured | Tokens in / out (avg) | AI cost per action | Shared by |
|---|---|---|---|---|
| **Match check** (`evaluate`) | 69 | ~3.1k / ~0.9k | **≈ ₹0.07** | one student × one job |
| **Read a JD** (`jd_parse`) | 38 | ~2.5k / ~1.3k | ≈ ₹0.08 | everyone on that job |
| **Practice questions** (`practice`) | 28 | ~1.6k / ~1.0k | ≈ ₹0.06 | everyone on that job |
| **Prep pack** (YouTube, news, Wikipedia) | 41 packs | avg **5 YouTube units** (searches are paid once and cached) | ~₹0 (free quota) | everyone on that job |
| **Open Search** (job boards) | — | 1 credit = 1 page of 10 jobs | platform budget (200 credits a month) | every client |

**What this tells us:** AI cost per action is small, even with a large safety margin for thinking tokens that manual mode doesn't count. Limits in this plan are set by **what a student needs in a placement season** and to **stop abuse**, not to protect cost. The things that are really scarce are **shared quotas** (YouTube units per day, Open Search credits), and those stay controlled by the platform. *Re-measure in API mode before pricing is final ([validate with data]).*

---

## 3. How the industry builds plans, and what we take from it

| Industry pattern | Evidence | What we take |
|---|---|---|
| **Hybrid pricing: base fee + usage meter** is now the norm for AI products | ~65% of SaaS firms use hybrid pricing (Bain, via HubSpot); seat-only pricing fell from 21% to 15% in a year | A plan = **access** (features on/off) + **one main meter** (match checks). Not a wallet of many credit types |
| **One meter people understand** | Jobscan sells "scans", Big Interview sells days of access | Our unit is a **match check**: one student × one job. Everything per job (JD read, prep, practice) is **included**, not counted |
| **Free plan as the funnel** | Jobscan: 5 free scans a month | **Free forever**, small: 3 match checks a month. Enough to see a real result on a real job |
| **Trial length** | 14 days is the most common (62% of 200 B2B products, ChartMogul 2026) | Students: **7 days** (a student decides fast; a season is short). Institutes: **30 days**, because a placement cell needs a committee sign-off |
| **Card up front converts best, but cuts sign-ups** | Card-required trials convert 25–60%, no-card 4–15%; opt-out sign-up volume is ~30% of opt-in (ChartMogul, Baremetrics) | **No card.** Indian students rarely have cards, and UPI mandates add friction. We want volume and word of mouth from campus |
| **Reverse trial**: start with the paid plan, drop to Free | Converts between a free trial and freemium (ChartMogul 2026) | Every new student starts on **Standard for 7 days**, then drops to Free. They have already seen prep and practice, so Free feels like a loss |
| **Education pilots** | LueinHire: paid pilot ₹250 per student for one cycle. PlacementPilot: 14-day trial, 20% off yearly | Institutes: free 30-day trial, then an optional **paid pilot for one programme and one season** |
| **Idle seats are the main complaint about per-seat pricing** | HubSpot's credit-pricing guide: the 50-seat purchase where only a fraction were active | **Bill institutes for students who join**, not enrolment. And **pool** the match checks across the institute |
| **Spending caps, alerts, no surprise overage** | HubSpot's buyer questions: overage, rollover, caps, rate locks | No automatic overage. At 80% we warn; at 100% we stop and offer a top-up. Prices are locked for a client's contract |
| **Grandfathering** | Common practice when plans change | Plans have **versions**. A client keeps its version until it renews or we move it |

---

## 4. Why our plans are the best value for money

1. **One price buys the whole loop for a job, not one tool.** A student pays once and gets the opening, the match, prep for that company and practice for their own gaps. Elsewhere that takes Jobscan (₹2,790+ a month, match only), plus LinkedIn Premium (₹1,400+, jobs), plus a mock-interview tool.
2. **Only what is used is counted.** The JD read, prep pack and practice questions are made once per job and shared, so they are never charged per student. Checking the same resume against the same job again is free.
3. **Institutes pay for students who join, and only during the season.** There is no charge for enrolled students who never sign in, and no charge for months with no placements.
4. **Pooled checks.** Unused checks from quiet students go to busy ones. A cell never sees "student X is out" while others have checks left.
5. **No surprise bills.** Hard caps with warnings, never automatic overage.
6. **Data is kept on downgrade.** Matches, prep and notes stay readable after a plan ends. Only new checks stop.

---

## 5. What counts (the meters)

**For students, the unit is a job added, not a score.** Adding a job (from Openings, from an Open Search result, or pasted by hand) runs everything for that job: read the JD, match the resume, build prep and practice. Students think "I'm going after 5 jobs", not "I'll run 5 evaluations", so we count what they think in.

| Meter | Counts when | Does not count | Resets |
|---|---|---|---|
| **Job added** (students' main meter) | A student adds a job to **My jobs**, from Openings, Open Search or pasted text. It is counted when the match succeeds | Browsing. Viewing a result. **Re-checking an added job, up to 3 times** (for example after editing the resume). Removing a job doesn't give the slot back. A failed read or score is refunded | Each billing month (from the student's start day) |
| **Open Search search** (students) | A student runs their own job-board search: 1 credit = 1 page of up to 10 jobs | **A search someone ran in the last 12 h** (served from the cache, so it costs us nothing). The platform's scheduled searches | Monthly |
| **Match check** (institutes' meter) | A new score on an institute job: a student checking their match, or the team uploading resumes. Taken from the **institute pool** | As for students: views, the same resume again, failures | Calendar month |
| **Answer review** *(future: graded practice, roadmap item 1)* | Each answer graded by the model | Writing notes, ticks | Monthly |
| **Seats** (institutes) | A student account that **joined** the institute (code or invite accepted) | Invited but not joined. Removed students free their seat | Live count |
| **Staff seats** (institutes) | Admin + recruiter accounts in the institute | — | Live count |

**The JD is read once per job, for everyone.** The app already keeps one parsed rubric per JD document (`rubric_service.get_or_create_rubric`, unique on document and version). When a student adds a job that someone else already added, the read is free. **The first read of a catalogue job is charged to the platform budget, not to the student**, so the first student doesn't pay for everyone after them. A pasted JD is new by definition, so it counts as that student's job.

**Safety limits for everyone, whatever the plan** (abuse, not pricing): 20 jobs added an hour per account, 5 Open Search searches an hour, 10 resumes uploaded a day, and 300 Openings list pages an hour (stops anyone copying our job list). There is no bulk export for students.

---

## 6. Student plans (students whose college hasn't bought)

### 6.1 How a student actually uses us

| Step | What the student does | What they get from us | Where Free stops |
|---|---|---|---|
| **1. Set up** (first 5 minutes) | Signs up (email OTP), uploads a resume, picks a track (MBA / Engineering) and **up to 10 companies to follow** | A feed of openings from those companies, ready on day 1 | — |
| **2. Discover** | Opens the feed, or runs an **Open Search** for jobs outside our company list | New openings with posted and apply-by dates. A **quick fit** hint on each card (keyword overlap with the resume, no AI cost, see Phase 6) helps them pick which jobs are worth adding | Free sees its 10 companies **1 day after we find a job**; paid sees every company **as soon as it's found**. Free gets 3 searches a month |
| **3. Add a job** | Adds an opening, an Open Search result, or pastes a JD from anywhere (LinkedIn, a WhatsApp forward) | The JD read, then their match: score, met / partly / missing for each requirement, and what to fix | **3 jobs a month** |
| **4. Prepare** | Opens the job's prep and practice | Company profile (Wikipedia / Wikidata) and recent news (Google News), both free sources. Videos and practice questions ordered by their own gaps | Free: company profile + news + the **top 3 gap questions**. Videos, all questions and notes are paid |
| **5. Apply and come back** | Applies on the company's page; gets an alert when new jobs land | The apply link, apply-by reminders, matched job alerts *(when built)* | Free: weekly alert email. Paid: daily alerts + apply-by reminders |

**When Free runs out, the student has already had the value:** a real match on 3 real jobs, a company brief, and the questions they'll likely be asked. Upgrade prompts appear at those points, and only there: a 4th job, a locked video, a 4th search, "seen yesterday on Standard".

### 6.2 What each plan includes

| | **Free** | **Trial** (7 days, reverse trial) | **Standard** | **Intensive** |
|---|---|---|---|---|
| **Price a month** | ₹0 | ₹0 | **₹299** | **₹499** |
| **Season pass** (3 months, proposed) | — | — | ₹799 (save 11%) | ₹1,299 (save 13%) |
| **Openings feed** | **10 companies picked from a dropdown** + the platform's Open Search fresher feed, jobs shown **24 h after we find them** | All companies, as soon as found | All companies, as soon as found | All companies, as soon as found |
| Jobs the institute or platform published | ✅ | ✅ | ✅ | ✅ |
| **Open Search searches** (1 credit = up to 10 jobs) | **3 a month** | 5 | 20 a month | 60 a month |
| **Jobs added** (Openings, Open Search or pasted; JD read + match + prep) | **3 a month** | **5 in total** | **30 a month** | **100 a month** |
| Re-check an added job (for example after a resume edit) | up to 3 times per job | up to 3 | up to 3 | up to 3 |
| Resumes in the library | 1 | 3 | 5 | 10 |
| Match: score + met / partly / missing for each requirement + what to fix | ✅ | ✅ | ✅ | ✅ |
| Prep: company profile (Wikipedia / Wikidata) + recent news | ✅ | ✅ | ✅ | ✅ |
| Prep: role and skill videos | — | ✅ | ✅ | ✅ |
| Practice questions | Top 3 gap questions per job | ✅ all + notes | ✅ all + notes | ✅ all + notes |
| Resume fixes for a job ([ADR-0019](adr/0019-resume-fixes.md)) | 1 fix per job, the rest shown as locked | ✅ all | ✅ all | ✅ all |
| Quick fit hint on openings (no AI) | ✅ | ✅ | ✅ | ✅ |
| Matched job alerts *(when built)* | Weekly | Daily | Daily + apply-by reminders | Daily + apply-by reminders |
| Answer reviews *(when built)* | — | 3 | 20 a month | 100 a month |
| **Top-up** (any plan) | 10 jobs for ₹99, valid 90 days | | | |

**Rules**
- **Trial:** starts at sign-up (after email OTP). One per email, and one per phone number when phone is added. On day 8 the account drops to Free automatically, with nothing to cancel. Jobs added in the trial stay, with their videos and all their questions (a gift that shows what paid feels like).
- **Following companies:** picked from a dropdown of our companies, which shows each one's new fresher jobs this week (§6.3). Free can change its 10 once a week, which stops someone rotating through every company daily. Paid sees every company and can still follow some to put them at the top.
- **The 1-day delay** uses `openings.first_seen_at`. A job whose apply-by date is within 2 days is shown to Free at once, so the delay never makes a student miss a deadline.
- **Open Search results** are stored under their real employer like the platform's own feed (ADR-0017). Every student's search therefore grows the shared catalogue, while the query text stays private to the student.
- **Unused jobs and searches don't roll over** monthly. A **season pass** gives its allowance for the whole 3 months (90 / 300 jobs) to fit the bursty placement season.
- **Downgrade:** everything already made stays readable. Locked parts show one line, "On Standard", and the upgrade action.
- **A student who joins an institute** moves to the institute's plan. Their own paid plan is paused (not charged) while the institute pays.

**What Free costs us per student a month, worst case** (to check in API mode): 3 jobs × (JD read ≈ ₹0.08 + match ≈ ₹0.07 + practice ≈ ₹0.06) + 3 searches × ≈ ₹0.23 (JSearch, third-party price of $25 for 10,000) ≈ **₹1.3**. Company profile and news come from free sources. Videos are left out of Free because the YouTube quota (10,000 units a day, about 100 searches) is shared by every client, and a pasted JD needs new video searches.

**Why these numbers** (assumptions to check in the pilot):
- A student in season goes after 15–40 jobs a month. Standard covers a normal season, and Intensive covers off-campus hunting.
- 3 jobs a month is enough to get a real result, a company brief and real questions, without giving the product away.
- 10 companies covers a student's dream list; "all companies, as soon as found" is the easiest upgrade to explain.
- **After the pilot, set each limit at the 90th percentile of real monthly use** (see Phase 5 analytics).

### 6.3 Checked against real data (dev catalogue, week to 9 Dec 2026)

| Question | Data | What it means |
|---|---|---|
| Does a 24 h delay make Free students miss jobs? | Only **1.4%** of 7,111 openings closed within a day of being found. Of the jobs that did close, the median was open 3 days | The delay costs a Free student almost nothing, which is fair. It is a **soft nudge, not the main reason to upgrade**. The job limit and the paid prep and fixes are |
| Is a feed from 10 companies worth opening? | 68 of 76 companies posted that week, a median of **12 new jobs each**. But only **43 entry-level or intern jobs**, from just 15 companies. Seniority is read from titles, so the true number is higher | A fresher who picks the wrong 10 sees mostly mid-level jobs. **The dropdown shows each company's new fresher jobs this week**, sorted by it, with the student's track pre-filtered |
| Where are the fresher jobs? | The platform's Open Search feed: **51 of its 69 open jobs are entry-level** | **Free also sees the platform's Open Search fresher feed, 24 h late.** It costs nothing extra (the platform already pays for it), and it's the best fresher source we have |

### 6.4 More value for the student (beyond limits)

Each idea below uses data only we have: each student's met / partly / missing result for each requirement of each job. Ordered by value for effort.

| # | Feature | What the student gets | Free | Paid | Cost to run | Effort |
|---|---|---|---|---|---|---|
| 1 | **Your gaps across your jobs** | "3 of your 5 jobs ask for SQL, and your resume doesn't show it." Tells them **what to learn next**, not only per job | The top gap | All gaps, by how many jobs need each | None (sums existing results) | S |
| 2 | **Resume fixes for this job** (competitors.md idea 5) | For each missing or partly met requirement: "add this if it's true", pointing at the resume line. Never invents experience | 1 fix per job, as a sample | All fixes | 1 AI call per job (≈ ₹0.07) | S–M |
| 3 | **Ready for this job?** | One line per job, from data we already have: match + prep opened + practice done → Ready / Almost / Not yet, with the next step | ✅ | ✅ | None | S |
| 4 | **Application tracker** (competitors.md idea 2) | Saved → Applied → Interview → Offer per job, with apply-by reminders. Brings them back; gives us the "shortlists" proof institutes want | ✅ | ✅ + reminders | None | S–M |
| 5 | **Invite a classmate** | Both get +2 jobs (at most +10 a month). Students ask "which college?" at sign-up | ✅ | ✅ | ≈ ₹0.4 per invite | S |
| 6 | **Weekly "best for you" email** | New openings from followed companies, ranked by quick fit, with apply-by dates | Weekly | Daily | Email sending (no mail service yet) | M |

**Why 5 matters for the business:** students pick their college at sign-up. When a college reaches about 20 sign-ups, the admin console shows it as an **institute lead**. Students then become our sales channel to placement cells: "42 of your students already use us; here is their readiness."

**Not worth building:** an AI chat assistant (ChatGPT already does that for free), a resume builder (a commodity), more free jobs (it gives the product away instead of showing its value).

---

## 7. Institute plans (the placement cell buys for its students)

| | **Trial** (30 days, free) | **Standard** | **Intensive** |
|---|---|---|---|
| **Price per joined student a month** | ₹0 | **₹279 / ₹249 / ₹229** at 100 / 500 / 1,000+ students | **₹449 / ₹399 / ₹359** |
| Students (seats) | up to **50** | as contracted (min 50) | as contracted (min 50) |
| **Match checks, pooled** | 10 per student (500 total) | **30 per student a month**, pooled | **100 per student a month**, pooled |
| Staff seats (institute admin + recruiters) | 3 | 5, +1 per 100 students | 10, +2 per 100 students |
| Programmes | 3 | no limit | no limit |
| Publish openings to students | 20 jobs | 200 a month | 500 a month |
| Team uploads: score resumes on a job (from the pool) | ✅ | ✅ | ✅ |
| Talent search over the institute's resumes | ✅ | ✅ | ✅ |
| Prep controls (approve, hide, block, sections) | ✅ | ✅ | ✅ |
| Practice questions for students | ✅ | ✅ | ✅ |
| Resume fixes for students ([ADR-0019](adr/0019-resume-fixes.md)) | ✅ | — | ✅ |
| Analytics: programmes, jobs, students | ✅ | ✅ | ✅ |
| CSV export of analytics | — | ✅ | ✅ |
| Answer reviews *(when built)*, pooled | 3 per student | 10 per student a month | 40 per student a month |
| Own Open Search searches (the cell's own queries) | — | — | 1 search set, 20 credits a month |
| Request companies for the careers-site list | — | 5 a season | 20 a season |
| Institute logo on student pages | — | — | ✅ |
| Support | email | email, 2 working days | named contact, same day |

**Rules**
- **Trial:** created by us from the admin console (no self-serve, since this is a sales-led buyer). The console shows day counts and usage, so we know who to call. At day 30 it **locks to read-only**: nothing is deleted, students can still read their results, and no new checks run. We can extend it once by 15 days.
- **Paid pilot (optional, after the trial):** one programme, one season (3 months), Standard rate, no minimum. It is a normal Standard plan with seat min 0.
- **Billing basis:** monthly, on the **highest number of joined students that month**, for the **months the cell chooses as its season** (default 6). Paying for all 12 months gives 2 months free.
- **The pool** = joined students × checks per student, refreshed monthly. Our ops team can set a **per-student cap** from the console (for example, at most 40 each), when the cell asks for one, so a few students can't use it all. The cell admin sees it but can't change it (decided 11 Dec).
- **When the pool runs out:** students see "Your institute's checks for this month are used". The cell admin gets a warning at 80% and can buy a pool top-up (proposed: 500 checks for ₹999).

---

## 8. Pricing update (proposal)

**Update 11 Dec (built):** prices unchanged. Resume fixes joined the paid tiers as their main upgrade reason (Free sees one fix per job; institute Intensive and the institute trial include them, Standard doesn't), with no separate charge until payments exist. These are plan **v2** (`catalog.VERSIONS`); existing clients move from the console.

**Prices stay as decided on 5 Dec.** They fit your ₹250–300 per student a month target for Standard. What changes is **how they are billed**, to answer the risk in competitors.md §7 that, billed all year, we sit at the top of the market.

| | Decided 5 Dec | **Proposed** | Why |
|---|---|---|---|
| Student Standard / Intensive | ₹299 / ₹499 a month, 30 / 100 scorings | **Same price.** The unit becomes **jobs added** (30 / 100, each with JD read, match, prep and practice), + Open Search 20 / 60 searches, + 3-month season pass ₹799 / ₹1,299, + top-up 10 jobs ₹99 | Placement is seasonal; a pass matches it and lowers the price per month |
| Student Free | 3 scorings | **3 jobs a month** + a feed of 10 chosen companies (1 day late) + 3 Open Search searches + company brief and news, + 7-day reverse trial (5 jobs, everything) | Built around the student's own flow (§6.1): Free gets real value on 3 real jobs, and the limits fall at the natural upgrade moments |
| Institute rates | per student a month, 12 months implied | **Same rates**, billed on **joined** students for the **season months** (default 6); 12 months = pay 10 | Removes idle-seat and off-season waste |
| Institute trial | none | **30 days free, ≤ 50 students**, then optional paid pilot | Sales-led buyer; competitors offer a 14-day trial or a paid pilot |

**What a student costs per year after the change:**

| Per student per year | |
|---|---|
| PlacementPilot (Foundation / Growth) | ₹350–600 |
| LueinHire (5 cycles) | ~₹995 |
| Big Interview (organisation) | ~₹1,000–1,800 ⚠️ |
| **Ours: Standard, 6-month season** | **₹1,374–1,674** (was ₹2,748–3,348) |
| **Ours: Intensive, 6-month season** | **₹2,154–2,694** (was ₹4,308–5,388) |
| Elevatescape (student pays) | ₹3,600 |
| Superset | quote; ₹6–24 lakh per college ⚠️ |

**The honest position:** Standard now sits in the middle of the market, not the top. It is still above PlacementPilot, so the pitch has to be per-job depth (§4) and paying only for students who join. The pilot report (matches per student, % who practised, shortlists) is what defends the price.

*Internal cost and margin figures stay in the finance workbook, not in this doc.*

---

## 9. What people see at a limit, at trial end, and on downgrade

| Situation | Student sees | Institute admin sees | API |
|---|---|---|---|
| 80% used | "1 of 5 jobs left" next to Add job | Banner on Analytics: "80% of this month's checks used" | — |
| Limit reached | "No checks left this month. Resets 3 Jan." + Upgrade / Top up | Same banner, red + Top up | `402 LIMIT_REACHED {meter, used, limit, resets_at}` |
| Feature not on plan | The section shows "On Standard" + Upgrade, never an error | — | `403 FEATURE_NOT_IN_PLAN {feature}` |
| Trial ended (student) | One line: "Trial ended, you're on Free" | — | — |
| Trial ended (institute) | "Your institute's access is paused"; results stay readable | "Trial ended. Contact us to continue"; everything readable | `402 PLAN_INACTIVE` on writes only |
| Suspended by us | Same as trial ended | Same, + the reason we wrote | `402 PLAN_INACTIVE` |

Each message is one short line, per the simple-UI rule.

---

## 10. The admin console (platform admin only)

Route `/admin`, for `role = admin` only, behind its own router dependency like `STAFF`. It is built from the shared components in docs/design-system.md.

### 10.1 Screens

| Screen | What it shows | Actions |
|---|---|---|
| **Today** (ops, [ADR-0020](adr/0020-ops-tab.md)) | Anyone by email (account, institute, plan, usage, emails sent, trial offers, History) · today's numbers and 14 days by day (sign-ups, active, trials in / out, paid, jobs, checks, model calls and cost, errors) · trials ending in 3 days, new this week, email not confirmed | **Start / Extend / Stop trial** for any email (no account yet: a trial offer used at sign-up) |
| **Clients** | One row per institute and per paying or trial student: name, type, plan, status (trial · active · past due · suspended · ended), trial days left, seats used / contracted, jobs or checks used / limit this month, last active. Filters: type, plan, status, "trial ending in 7 days", "hit a limit" | Open · New institute (starts a trial) |
| **Client → Overview** | Plan + version, period, usage meters with bars, seats, staff list, programmes, last 30 days of activity | **Change plan** · **Start / Extend / Stop trial** · **Suspend / Resume** · **Grant checks** (one-off, with a reason) · **Override a limit** (just for this client, optional end date) · **Reset this month's usage** · Add staff · Resend invite |
| **Client → Usage** | Daily jobs added (students) or checks (institutes), Open Search searches and credits, answer reviews; per programme and per student (institutes); limit hits | CSV |
| **Client → Cost** | AI cost from `llm_calls`, YouTube units and Open Search credits from `api_calls` / `jsearch_calls`, per month, next to plan revenue | — |
| **Client → History** | Every change made to this client: who, when, old → new, reason | — |
| **Plans** | Each plan and its versions: price, features, limits, as a table. How many clients are on each version | **New version** (copy + edit) · Move clients to a version · Retire a version (no new sign-ups) |
| **Analytics** | Revenue booked this month (plan price × seats, not payments yet) · active institutes and students (daily / weekly) · trials started → converted, by week · jobs added and checks per day · Open Search credits by pool · limit hits (upsell list) · cost per client vs revenue · top features used | Date range · CSV |
| **Controls** | Global switches: pause new sign-ups, pause trials, pause Open Search, pause prep gathering, pause all scoring (incident). Safety limits (§5). The YouTube and Open Search budget | Each switch asks for a reason and is logged |

### 10.2 Who sees what

| | Platform admin (us) | Institute admin (cell head) | Recruiter (cell staff) | Student |
|---|---|---|---|---|
| `/admin` console | ✅ all clients | — | — | — |
| Institute settings: seats, usage, staff, invite students | ✅ (any institute) | ✅ own | view usage | — |
| Per-student cap | ✅ set (console) | view | view | — |
| Jobs, prep, analytics | ✅ any institute (read-only "view as", logged) | ✅ own | ✅ own | — |
| Openings catalogue and syncs, company list | ✅ manage | view, publish | view, publish | published jobs only |
| Own plan and usage | — | institute's | institute's | ✅ own |

---

## 11. Data model and how limits are enforced

### 11.1 Tables (one migration per phase, ids 0024+)

| Table | Key columns | Notes |
|---|---|---|
| `organizations` | name, kind (`institute`), invite_code, logo, status | A direct student has no organisation; their plan hangs on the user |
| `users` + | `organization_id` (null for direct students and platform admins), role adds `org_admin` | `admin` stays the platform admin |
| `plans` | code (`student_standard`), version, audience (`student`/`institute`), price_paise, billing (`month`/`season`), `entitlements` JSONB, retired_at | Entitlements: `{"features": {"prep_full": true, …}, "limits": {"match_check": 30, …}}`. Seeded from §6–7 |
| `subscriptions` | holder (org or user, exactly one), plan_id, status, trial_ends_at, period_start, period_end, seats_contracted, `overrides` JSONB, per_student_cap | One current row per holder; history kept |
| `usage_events` | subscription_id, user_id, meter, qty (+1 hold / −1 refund), state (`held`/`charged`/`refunded`), ref (e.g. job_candidate id + resume id), created_at | Unique on (meter, ref) so a retry can't charge twice. Sums give "used" |
| `grants` | subscription_id, meter, qty, expires_at, reason, by | Top-ups and one-off credits |
| `admin_actions` | actor, target, action, before, after, reason | The History tab and audit trail |
| Scoping columns | `organization_id` on jobs, candidates, programmes, prep blocks, opening boards | Phase 1 |

### 11.2 Enforcement

- **One resolver:** `entitlements_for(user) → Entitlements`, built from the plan version, then the subscription's overrides, then the global Controls, with active grants added on top. It is cached per request.
- **Feature gates:** `require_feature("prep_full")` is a route dependency. Partial features (Free practice: 3 questions; Free prep: company only) are cut in the service, the same way prep sections are cut today.
- **Meters, the JSearch pattern:** in the request, inside a short transaction, lock the subscription row (`FOR UPDATE`), check `used + held < limit`, and insert a `held` event. Then commit. No transaction stays open during the LLM call ([ADR-0007]). The worker marks it `charged` on success or `refunded` on failure.
- **Idempotent:** the `ref` unique key means re-checking the same resume on the same job finds the existing event and charges nothing.
- **Institute pool:** the same lock is on the institute's subscription, so concurrent checks from 500 students can't overshoot. The per-student cap is checked in the same step.
- **Errors:** `402 LIMIT_REACHED` and `403 FEATURE_NOT_IN_PLAN`, both in `core/errors.py`, with a frontend handler that shows the one-line message from §9.
- **Periods:** a student's month runs from their start day; an institute's month is the calendar month. The worker's upkeep ends trials, rolls periods and sends the 80% warning, each once.

---

## 12. Implementation plan, in order

Each phase ends working end to end, with tests, a browser check at 1280 / 390 px, a PROJECT_LOG entry, and an ADR where noted. Migrations are tested step by step with explicit revision ids. Prototype first: the main flow and the risky paths are tested; polish is listed as follow-ups.

### Phase 0: Decisions (no code)
- You confirm §14. Write **ADR-0018: institutes, plans and limits**.
- **Done when:** the ADR is accepted, and competitors.md "Our prices" is updated to the decided billing basis.

### Phase 1: Institutes (data split by institute). *Largest and riskiest, and it comes first because everything else hangs on it*
- `organizations`, `users.organization_id`, the `org_admin` role. Scope jobs, candidates, programmes, publishing board, prep blocks, analytics and talent search by organisation. The openings catalogue, company list and prep cache stay shared.
- Migration: create **"Demo Institute"** and move every existing team user, candidate, job and programme into it, so the demo works unchanged.
- Students join by **invite code** at sign-up (or invite link). Direct students have no organisation and see a platform-curated board.
- **Tests:**
  - **Isolation suite**, the main test. Two institutes A and B: for every team and `/me` endpoint, B's ids answer 404 to A. It walks the router list automatically, so a new endpoint without a test fails.
  - Analytics counts only the caller's institute.
  - A programme name can repeat across institutes.
  - The demo data still loads (`make demo`, `make demo-candidates`).
- **Validate:** row counts per table before and after the migration match. Browser check as A's admin, A's student and B's student. Up 0024 / down 0023 / up 0024 with explicit ids.

### Phase 2: Plans, subscriptions and the meters
- `plans` (seeded from §6–7), `subscriptions`, `usage_events`, `grants`; the resolver.
- Meters: **match check** on institute jobs (Check my match, team uploads; institute pool). For students, **job added**: today's Check my match on a published job counts as one; Phase 6 adds the other ways in. Up to 3 re-checks per job are free.
- Every existing account gets a subscription: Demo Institute → Institute Standard; direct candidates → Student Free.
- **Tests:**
  - Unit: the resolver (plan + override + control + grant), period maths across month ends.
  - Integration:
    - the limit is reached → 402;
    - **two checks at once with one left → exactly one runs** (concurrency);
    - a failed score is refunded;
    - the same resume and job again charges nothing; a new resume on the same job charges 1;
    - the pool and the per-student cap;
    - a grant adds and expires.
- **Validate:** run 12 demo candidates through real checks in manual mode, then compare `usage_events` with `job_candidates` one to one.

### Phase 3: Feature gates and trials
- Gates for prep (Free = company profile + news, no videos), practice (Free = top 3 gap questions), resume library and staff seats.
- **Email OTP at sign-up** (trial abuse); one trial per email.
- Student reverse trial at sign-up; institute trial created by us. The worker's upkeep ends trials (student → Free, institute → read-only) and sends the 80% warnings.
- The frontend: a usage line by Check my match, the "On Standard" lock, and the §9 messages.
- **Tests:**
  - Each gate at each plan, as a table-driven test.
  - Trial end: a clock is moved and the upkeep runs once (and only once).
  - Institute read-only: reads 200, writes 402.
  - OTP: wrong, expired and reused codes.
- **Validate:** walk through a student from sign-up to trial end to Free, and an institute from trial to read-only, in the browser at both sizes.

### Phase 4: Admin console, managing clients
- `/admin`: Clients, Client → Overview / Usage / History, Plans (versions), Controls; `admin_actions` on every change.
- Institute-admin settings page (seats, usage, staff, invite; the per-student cap shown, set by us in the console).
- **Tests:**
  - Every console action changes the right row and writes a History row.
  - Non-admins get 403 on every `/admin` route (the same automatic route walk as Phase 1).
  - An override beats the plan; a moved client gets the new version's limits.
  - A global pause stops new checks within one request.
- **Validate:** you run the use cases in §13 by hand on dev.

### Phase 5: Admin analytics
- Revenue booked, active users, trial conversion, checks per day, limit hits, cost per client from the existing ledgers, feature use, and a CSV.
- **Tests:** each number is checked against a fixed seeded dataset with known answers.
- **Validate:** every figure on the page is rechecked with a SQL query against dev data before it's shown ([validate with data]). Anything that is mostly noise is dropped.
- **Measure:** this is where the real p50 / p90 checks per student per month come from, to re-set limits after the pilot.

### Phase 6: The direct student's flow (§6.1; needed to sell the student plan)
- **My jobs, three ways in:** add any opening, add an Open Search result, or paste a JD. Each makes a private job for that student: JD read (reused when someone else added the same JD), match, prep, practice. It counts as one job added.
- **Follow companies:** a `followed_companies` table; up to 10 on Free, changeable once a week. Picked at onboarding.
- **The feed:** Free sees followed companies only, with jobs shown when `first_seen_at` is a day old (or at once if apply-by is within 2 days). Paid sees everything as soon as found. This is enforced in the openings query, not in the page.
- **Student Open Search:** a student types a role and city. The query is cleaned (lower case, spacing) so the same search hits the 12 h cache for free. It runs 1 page through the existing `jsearch` client with credit hold and refund, and stores the results under real employers. The student sees their results; the query stays private.
- **Credit budgets:** separate pools inside the JSearch plan: platform feed, student searches and institute searches. Each pool has its own cap, so students can't use up the platform feed. **Before this phase, move off the 200-credit free JSearch tier** (third-party prices: $25 for 10,000, $75 for 50,000; check the vendor's page).
- **Lite prep for Free:** company profile (Wikipedia / Wikidata) + Google News. Videos are skipped for Free (YouTube quota).
- **Value features (§6.4), in order:** Ready for this job? → Your gaps across your jobs → Resume fixes (paid, 1 sample on Free) → Application tracker → Invite a classmate (with college at sign-up and the institute-lead list in the console). Each gets its own tests: gap totals checked against `criterion_evaluations` by SQL; fixes never add a skill that isn't in the resume (checked on the stress corpus); a referral credits once per new verified account.
- **Quick fit hint:** a keyword overlap between the resume and the opening (Postgres full-text, no AI call), shown as "Many / Some / Few of your skills". It helps a Free student choose their 3 jobs. Label it as a hint, never as a score.
- **Tests:**
  - Own jobs are private (the isolation route walk from Phase 1 covers `/me/jobs`).
  - Adding the same opening twice charges once. A second student adding the same JD gets the rubric without a new `jd_parse` call. A failed parse is refunded.
  - Free feed: an opening found 23 h ago is hidden, one found 25 h ago is shown, and one closing tomorrow is shown at once. An unfollowed company is never shown. The 11th follow is refused, and a second change in one week is refused.
  - Open Search: the same query twice in 12 h costs 1 credit, not 2. The 4th search on Free gets 402. A refused key costs 0. The student pool cap is never passed.
- **Validate:** a new Free student goes from sign-up → follow 10 → add 3 jobs (one opening, one search result, one pasted) → prep → practice, in the browser at 1280 and 390 px. Compare the counts in `usage_events` and `jsearch_calls` with what the screen says. Check on dev data how many of the 10 most-followed companies posted in the last week, so the Free feed is never empty.

### Phase 7: Payments (separate plan when we get here)
- Razorpay: student subscriptions, season passes, top-ups (UPI); institute invoices with GST. Until then, we set plans by hand in the console after an offline payment.

**Order and rough size:** 0 → 1 (L) → 2 (M) → 3 (M) → 4 (M) → 5 (S–M) → 6 (M) → 7 (L). Phases 1–4 are the minimum to sell to a first institute; 6–7 are needed to sell to students directly.

---

## 13. Use cases (acceptance checks)

| # | Who | Given | When | Then |
|---|---|---|---|---|
| U1 | Student | New sign-up, email verified | Signs up, picks a track and 10 companies | Trial: 5 jobs, 5 searches, every company, full prep and practice, "7 days left" |
| U1a | Student | Free, follows 10 companies | Opens the feed | Only those companies; jobs found today are missing, unless they close within 2 days |
| U1b | Student | Free, 3 searches used | Runs a 4th Open Search | "No searches left this month" + Upgrade; no credit spent |
| U1c | Student | Free | Searches "management trainee Mumbai", which another student searched 2 h ago | Results at once; their search count is not reduced; no credit spent |
| U1d | Student | Free | Pastes a JD from LinkedIn | Counted as 1 job added; match, company brief, news and 3 gap questions appear; videos show "On Standard" |
| U2 | Student | Trial on day 8 | Opens a job added in the trial | Still full (videos, all questions); new jobs follow Free limits: 3 a month, followed companies only |
| U3 | Student | Free, 3 of 3 jobs added | Adds a 4th | "No jobs left this month. Resets {date}" + Upgrade / Top up; nothing is read or scored |
| U4 | Student | Standard | Re-checks an added job after editing the resume | No job used (up to 3 re-checks per job) |
| U5 | Student | Standard | A 4th re-check on the same job | Refused: "Re-checks for this job are used"; other jobs are unaffected |
| U6 | Student | 1 job left, two tabs | Adds two different jobs at once | One is added; the other gets the limit message |
| U7 | Student | Reading or scoring fails (provider error) | — | The job is refunded; the count goes back |
| U8 | Platform admin | New college | Creates the institute (starts a trial) | Invite code made; trial limits apply; it shows in Clients as "Trial, 30 days" |
| U9 | Student | Has an institute's code | Signs up with it | Joins the institute and uses a seat; sees only that institute's jobs |
| U10 | Institute B's recruiter | — | Opens institute A's job, candidate or analytics URL | 404 |
| U11 | Institute admin | Pool at 80% | — | Banner on Analytics; we see them on the "hit a limit" list |
| U12 | Platform admin (ops) | Sets the institute's per-student cap to 40 in the console | A student reaches 40 | That student is stopped; others continue. The institute admin sees the cap and can't change it |
| U13 | Platform admin | Institute trial at day 30 | Upkeep runs | Institute is read-only; reads work, writes answer 402; nothing deleted |
| U14 | Platform admin | Trial client asks for time | Extend trial +15 days with a reason | New end date; History row shows who, when and why |
| U15 | Platform admin | Client needs more | Override match checks to 50 per student until 31 Jan | Their limit is 50 until then, then back to the plan's |
| U16 | Platform admin | Plan change | Makes Standard v2 (35 checks) | New clients get v2; existing ones stay on v1 until moved |
| U17 | Platform admin | Provider outage | Controls → pause all scoring | New checks answer "Paused for maintenance"; nothing is charged; logged |
| U18 | Platform admin | Month end | Opens Analytics | Revenue booked, conversion and cost per client match SQL rechecks |
| U19 | Recruiter | — | Opens /admin | 403 |
| U20 | Student who joined an institute | Had a paid student plan | Joins | Their own plan is paused, not charged; institute limits apply |

---

## 14. Decisions needed before Phase 1

| # | Decision | Recommended |
|---|---|---|
| D1 | Billing basis for institutes | Joined students, season months (default 6), 12 months = pay 10 |
| D2 | Student trial | 7-day reverse trial: 5 jobs, 5 searches, everything on, no card |
| D3 | Institute trial | 30 days free, ≤ 50 students, 3 staff, then optional paid pilot |
| D4 | Limits in §6–7 as the starting values | Yes, and re-set at p90 of real use after the pilot |
| D5 | Season pass ₹799 / ₹1,299 and top-up ₹99 for 15 | Yes |
| D6 | Student Free (**confirmed 11 Dec**: 24 h after we find a job; companies from a dropdown) | 3 jobs a month; 10 followed companies + the platform's Open Search fresher feed, 24 h late; 3 Open Search searches; company brief + news; top 3 gap questions; no videos. The full match stays visible, since it is the hook |
| D9 | Student unit = **job added** (JD read + match + prep + practice), not a score | Yes. It's what students count in, and the JD read is shared anyway |
| D10 | Move to a paid JSearch plan, with separate credit pools for the platform feed, students and institutes | Yes, before Phase 6 |
| D11 | Add the §6.4 value features to Phase 6, in order 3 → 1 → 2 → 4 → 5 (6 waits for email) | Yes. 1 and 3 cost nothing to run and use data we already have |
| D7 | Phase 1 before any limits (data split by institute first) | Yes. Limits mean nothing while all institutes share one workspace |
| D8 | Payments later (manual plan changes until Phase 7) | Yes |

## 15. Risks

- **Phase 1 touches every query.** The automatic isolation route-walk test is the guard. Ship it before anything else.
- **Limits are guesses until the pilot.** Treat §6–7 as v1, and change them through plan versions, not code.
- **Shared quotas** (YouTube 10k units a day, Open Search credits) don't grow with clients. Free students' searches make Open Search cost grow with sign-ups (at most ≈ ₹0.70 per Free student a month), so the student pool has a hard monthly cap, and the admin console shows it next to sign-ups. Watch YouTube units on Analytics.
- **An empty Free feed** (10 companies with no new jobs this week) would make Free look dead. Onboarding should suggest companies that posted recently.
- **Trial abuse** without email OTP. OTP ships with trials in Phase 3, not later.
- **Token cost isn't measured in API mode yet.** Re-measure before final prices.

## Sources

- [ChartMogul SaaS Conversion Report 2026](https://chartmogul.com/reports/saas-conversion-report/): trial length, card vs no-card, reverse trials
- [Baremetrics: trial conversion metrics](https://baremetrics.com/blog/trial-conversion-rate-metrics-explained): opt-in vs opt-out
- [HubSpot: buyer's guide to credit-based AI pricing](https://blog.hubspot.com/website/ai-credits-buyers-guide) and [why AI platforms move to credits](https://blog.hubspot.com/website/why-ai-usage-based-pricing): hybrid share, idle seats, caps
- [Chargebee: prepaid credit pricing guide](https://www.chargebee.com/resources/pricing-labs/prepaid-credit-pricing-guide/)
- [Jobscan free plan (OphyAI, 2026)](https://ophyai.com/blog/career-advice/best-ai-tools-for-job-seekers): 5 free scans a month
- Competitor prices: [research/competitors.md](research/competitors.md) (4 Dec 2026)

[validate with data]: PROJECT_LOG.md#standing-rules-how-we-work
[ADR-0007]: adr/0007-stress-test-fixes.md
