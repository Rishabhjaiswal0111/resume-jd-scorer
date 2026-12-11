# ADR-0017: Global search: job-board openings through JSearch, on a schedule, within a credit budget

- **Status:** accepted, 2026-12-03.
- **Request:** "Implement docs/plan-jsearch-openings.md. Cron based and triggerable; the search query visible and editable; credits tracked (200 searches a month); caching; tell job-board jobs from careers-site jobs (the client UI says 'Global search', not the vendor); default query: freshers, all sectors, all companies. Make very few real API calls."
- **Plan:** [plan-jsearch-openings.md](../plan-jsearch-openings.md).
- **Name (2026-12-07):** people see **"Open Search"** (you: "rename global search to a more sale-able term"). "Global search" stays the name in code, API paths (`/openings/global-search`, `origin=global`), keys (`global-search`) and this ADR. The display name is one constant, `jsearch.SECTOR`; migration 0023 renamed the stored name and sector of the feed and its jobs. "OpenSearch" (one word) is Amazon's search product: check before using the name in a logo or trademark.

## Context
- Careers-site openings ([ADR-0012](0012-job-openings.md)) cover ~76 large companies. Indian mass recruiters and mid-size firms hiring freshers post on Naukri, LinkedIn, Indeed, Apna, Shine and similar boards, none of which has a public search API.
- JSearch (OpenWeb Ninja) reads Google for Jobs, which lists jobs from all of them. It is paid by the page.

## Facts checked (not assumed)
- **API (search-v2 OpenAPI spec, 2026-12-03):** `GET https://api.openwebninja.com/jsearch/search-v2`, key in `x-api-key`. Paging is by `cursor` only. `num_pages` 1–20, and *each page (up to 10 jobs) costs one credit*. Filters: `country`, `date_posted` (all/today/3days/week/month), `job_requirements`, `employment_types`, `work_from_home`, `radius`, `exclude_job_publishers`, `fields`; the query may say "via <publisher>". No quota headers are documented.
- **One real call** (1 credit; the answer is `backend/tests/fixtures/jsearch/search_fresher_india.json`), "fresher jobs in India", `country=in`, `date_posted=week`:
  - 10 jobs, a `cursor` for the next page; 2.8 s.
  - The answer carries `x-rapidapi-billing: Queries=1; Requests=1`, so what was charged is recorded, not guessed.
  - `job_id` is ~800 characters; `job_uid` (24 characters) is the stable id we use.
  - Publishers: LinkedIn ×2, Shine ×2, Apna, Glassdoor, Olibr, JobLeads, WorkIndia, Kit Job, Jooble.
  - Posted date on 10/10, `job_location` 9/10, `job_city` 6/10, description median ~1,000 characters.
  - `job_employment_type` uses an en dash ("Full–time"), so the `job_employment_types` codes are used.
- The scheduled run on the dev database the same day stored 9 of 10 jobs (S&P Global was dropped: its careers site is read already) for 1 credit.

### Search wording, tested 2026-12-04 (39 real calls, 39 credits)
Asked: "make it useful for MBA and engineering students; get the most from each call". One call is one page of at most 10 jobs, whatever is asked, so the aim is 10 *relevant, new* jobs per credit. Every variant used `country=in`, one page; raw answers were kept and judged by hand.

| Tried | Jobs on the page | What came back |
|---|---|---|
| "fresher jobs in India" (the first default) | 10 | ~2 fit: sales associate, data entry, B.Com, IT technician |
| + `job_requirements=no_experience,under_3_years…` + `employment_types` | **0** | the filters empty Indian searches |
| "graduate engineer trainee in India" + `no_experience` | **0** | (6 without it) |
| + `employment_types=FULLTIME,INTERN` | 3 | (6 without it) |
| `exclude_job_publishers` (6 low-quality boards) | 5 | the same page with 5 removed, **not refilled** |
| `A OR B OR C` (2 wordings) | **0**, 0 | OR is not understood |
| "… via linkedin" | 1 | |
| "campus hiring 2026 batch …", "B.Tech fresher jobs in India" | 0, 0 | narrow phrases find nothing |
| "graduate engineer trainee in India", week | 6 | without "in India": **10** (country=in already limits) |
| **"graduate engineer trainee"**, week | 10 | 10/10 fit (GE, Johnson Controls, Bondada…) |
| **"software engineer fresher"**, week | 10 | ~7/10 fit |
| **"management trainee"**, week | 10 | ~8/10 fit (Genpact ×2, marketing / operations trainees) |
| **"entry level analyst"**, week | 10 | ~8/10 fit (Citi, Merck, Quess) |
| "MBA fresher jobs", week | 10 | ~4/10 fit (mall surveys, sales) |
| "associate consultant", week | 10 | half are doctors ("Consultant Anaesthetist") |
| "business analyst fresher", "associate software engineer fresher" | 3 / 0, 1 / 0 | same query, 3days / week: answers vary call to call |

- With the last 3 days only, the four chosen searches gave 8, 5, (not tried), 10 jobs.
- **Posted dates went missing:** 185 of 195 jobs (38 of 39 answers) had none, against 10 of 10 the day before. The parser dropped undated jobs, so a run would have spent credits and stored nothing.
- Placeholder employers ("Recognized", "Leading", "Nameless", "Important Group", "Confidential company") were 5 of the 40 jobs of the four chosen searches. The same job on two boards (another `job_uid`) appeared on 3 of the 4 pages; "Management Trainee – MBA Fresher HR BFSI" 4 times on one page.
- End to end (dev, the four searches, from the cache, 0 credits): 40 jobs → 5 placeholders left out, 2 duplicates removed, 1 dropped (careers site read already) → **32 stored**. About 27 fit an MBA or engineering graduate (vs ~2 of 10 before); 27 are entry level or intern; the existing role rules tag 18 `engineering` and 12 `mba`.

## Decision

### One feed, many employers
- **Apart from the company list** (you: "companies job search and global search should be different"): Global search has its own page (`/openings/global-search`, API `/api/v1/openings/global-search`, `global_search_service`). It holds the **searches** (one per line), pages per search (1–5) and how often it runs (`every_hours`), with Test, Search now and its run history. It is not listed, counted or editable as a company, and can't be added as one.
- Underneath, it is stored as one `opening_companies` row (`source = "jsearch"`, key `global-search`). That way syncs, the schedule, run history (`opening_fetches`) and `make timings` treat it like any other source, with no second pipeline to keep in step.
- **Default** (from the test above; `jsearch.DEFAULT_QUERIES`): four role titles graduates are hired under: "graduate engineer trainee", "software engineer fresher", "management trainee", "entry level analyst". 1 page each, every 72 hours, asking for the last 3 days: at most **40 credits a month**, no days missed, little overlap. Students pick their side with the Openings page's existing **Track** filter (MBA / Engineering).
- **No experience / job-type filters, no OR, no publisher exclusion:** each emptied or shrank the page (above) while costing the same credit. A search is a plain role title, without "in India".
- **Undated jobs** get the time their answer was fetched (the `date_posted` window bounds their real age); on a re-read a feed job keeps its earliest date, so it never looks newer.
- **Left out:** jobs with a placeholder employer. **Kept once:** the same employer + title from several boards, within a run and against the feed's open jobs. Each run's notes count, per search, `left_out`, `undated` and `duplicates`.
- Each job is stored under its **real employer** (`company_key = "jsearch:<slug>"`), with `publisher` (LinkedIn, Naukri, …) and `feed_key` (the feed that found it). The company filter shows employers.
- A job whose employer is a company whose careers site we read already is **dropped**: that copy is fuller and closes when the job does.
- Jobs are **never auto-closed** (a search never sees every job). They leave the list when they pass the age window.

### Date range
| When a search runs | `date_posted` sent | Why |
|---|---|---|
| Its first run, or more than 78 h after its last call | `week` | as wide as the list's window (`OPENINGS_MAX_AGE_DAYS` = 7; `month` if that is over 7) |
| Within 78 h of its last call (every scheduled run: 72 h + 6 h slack) | `3days` | the days before are stored already |

- The window is per search, from its last real call in `jsearch_calls` (`_date_posted`). "Search now" between runs is therefore `3days` too, and free within 12 h (cache).
- After the call, a job is kept if its date is within `OPENINGS_MAX_AGE_DAYS`. An undated job (most, since 2026-12-04) is dated when it was found, so the date range asked for is the only bound on its real age: **up to ~3 days old when found, listed up to 7 days after**.

### Credits: a ledger, a hard limit, a cache
- **Ledger:** `jsearch_calls`, one row per real call. Each row holds 1 credit *before* the call, under an advisory lock, so two runs can't both take the last credit; it is then updated with what was charged. A refused key (401/403) costs 0. Credits used this month = the sum since the 1st (UTC).
- **Limit:** `JSEARCH_MONTHLY_CREDITS` (default 200). A call that would pass it is never made; a run with nothing left is recorded as **skipped** (`over_budget`), not failed. No key: skipped (`no_api_key`), nothing called.
- **Cache:** the same search (query + filters + page) within `JSEARCH_CACHE_HOURS` (12) is read from the stored answer. "Check now" and "Test" are therefore free when repeated. The date window is not part of the cache key, because a recent wider page holds what a narrower ask would.
- **Fewer wasted credits:**
  - a search that ran in the last 78 hours (the 72-hour schedule plus slack) asks only for `date_posted=3days`, so a page brings new jobs, not stored ones;
  - one page per call, and paging stops at a page with fewer than 10 jobs;
  - no retries;
  - no `/job-details` calls (the search answer has the description).

### Schedule ("cron") and triggers
- The worker's upkeep loop (the same loop that re-checks YouTube videos) checks every `OPENINGS_SCHEDULE_POLL_MINUTES` (5), under the sync lock, so one process starts it:
  - a **full careers-site sync** when the last one is `OPENINGS_AUTO_SYNC_HOURS` (12) old;
  - **each Global search feed** when its last run is `every_hours` old.
- A full sync (scheduled, "Sync latest data" or `make openings`) includes a feed **only when it is due**. "Check now" on the feed runs it at once: it ignores the schedule, but not the cache or the limit.
- Scheduled runs show as "Scheduled" in history. `OPENINGS_SCHEDULE_ENABLED=false` turns the schedule off (tests do).

### What people see
- **Openings page:** three tabs, **Company openings** (careers sites and ones added by hand) | **Global search** | **Published**, each with its own list, counts and filters. The API's `origin` is `companies` or `global`. On phones the tabs read "Companies" / "Global", and the tab row scrolls rather than the page.
  - Each Global search job shows "via LinkedIn" (or similar), and its link says "Apply page", not "Careers page".
  - The "Global search" badge appears only where both kinds are mixed (Published, an opening's own page).
- The vendor's name appears nowhere in the app. The candidate page shows the job like any other.
- **Global search page:**
  - "Credits this month: used / limit";
  - the next run time;
  - credits and saved (cached) pages per run;
  - "At most N credits a month" while editing.
- **Debugging:** `make global-search` prints credits, the searches and schedule, and the latest calls, with the API's own error text for a failed one (kept in `jsearch_calls.response`, which the cache never reads). Each call is also logged (`jsearch_called` / `jsearch_call_failed`), and each run's `opening_fetches.notes` records, per search, its date window, pages called vs cached, and any error.
- `make timings` has a Global search section: calls, credits, jobs and time, by status and trigger, plus credits this month.

## Consequences
- **Spend is bounded:** cost can't pass the limit, and is visible per run and per month.
- **Data quality is Google's:** employer names can be noisy ("kishore9989"), answers vary between identical calls, and posted dates may be missing (then the date is when we found it). The search wording does the fresher selection.
- **Role rules:** a mechanical "Graduate Engineer Trainee" is tagged `software_engineering` (track `engineering` is right). The role-family rules in roles.toml could be widened.
- **Same job twice:** caught by employer + title. A job reposted with a reworded title is still shown twice.
- **Closed jobs still listed (checked 2026-12-04):** Google keeps a job for hours or days after it closes. "Associate Financial Analyst" (The Job Shop, LinkedIn) came back in a `3days` answer, yet LinkedIn, signed in, showed "16 hours ago · 47 applicants · No longer accepting applications". JSearch's answer had nothing to tell: no date, no status, one apply link.
  - Opening the 41 stored links without a login: 20 opened (200), 19 were refused to scripts (401/403: Indeed, Glassdoor, JobLeads, SimplyHired, BeBee…), and 2 LinkedIn links gave **404**, one of them this closed job. 9 other LinkedIn jobs gave 200. Repeated requests get 429.
  - So, for LinkedIn, a 404 without a login *probably* means closed (one confirmed case; the second, Hedwig Flow, is unconfirmed), and 401/403/429 mean "can't tell". A link check built on this is proposed, not built.
- **Experience in the description:** the same job asks for "6–7 years"; Google matched it to "entry level analyst" through the word "Associate". The title-based level says Mid, so the Entry filter hides it, but the Global search tab shows it. JSearch's own experience fields are empty.
- **Vendor risk:** JSearch is unofficial (it reads Google). If it changes, the feed fails on its own; careers sites are unaffected.
- **Security:** the key is a `SecretStr`. It is sent only in a header and is never stored in `jsearch_calls.params`, `api_calls` or logs (tested).
- **Terms:** check OpenWeb Ninja's terms on showing descriptions on the public candidate page before wide use.
- **Not built:** a Freshers filter across all sources (plan Phase 3). Seniority comes from titles, so "Software Developer (Freshers Can apply)" shows as Mid level.
- **To revisit:** if JSearch's dates come back, nothing changes (a real date wins). Re-test the wording if relevance drops; `make global-search` and each run's notes show pages, jobs and what was left out.
