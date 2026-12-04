# Plan: fresher openings from job boards through JSearch (2026-12-03)

**Status:** Phases 1, 2 and 4 built 2026-12-03 as "Global search" ([ADR-0017](adr/0017-global-search-jsearch.md)). Phase 0 was cut to one real call (credits are scarce). Phase 3 (Freshers filter for all sources) is not built. Phase 0's question was answered on 2026-12-04 with 39 real calls: `job_requirements` / `employment_types` empty or shrink Indian searches, so `fresher_only` was not built; the default is four role titles instead (ADR-0017, "Search wording").

## Goal

Show **recent (last 7 days) jobs in India for fresh graduates** of MBA and engineering
colleges, including jobs that are posted only on LinkedIn, Naukri, Indeed or foundit.
The placement team can then filter and publish them like the openings we already have.

## Why JSearch

The openings we have today come from each company's own careers site (ADR-0012).
- **Strength:** free and reliable.
- **Gap:** it only covers about 70 large companies, mostly MNCs and tech firms. Indian
  mass-recruiters and mid-size firms that hire freshers (GET and MT programs, banks,
  FMCG, IT services) mostly post on Naukri and LinkedIn.

None of LinkedIn, Indeed, Naukri or Monster/foundit has a public job-search API. JSearch
(OpenWeb Ninja) reads Google for Jobs, which lists jobs from all of them, and returns
JSON.

| | |
|---|---|
| Endpoint | `GET https://api.openwebninja.com/jsearch/search-v2` |
| Auth | `x-api-key` header |
| Useful params | `query`, `country=in`, `date_posted=today\|3days\|week`, `job_requirements=no_experience,under_3_years_experience`, `employment_types=FULLTIME,INTERN`, `num_pages`, `cursor` |
| Cost | 1 request credit = 1 page = up to 10 jobs. Free tier about 100 requests/month. Paid about $25/month for 10,000 (third-party figures; check the pricing page) |
| Risks | Unofficial: it scrapes Google. Results depend on Google's index. Small vendor. The fresher filter is Google's guess |

**Alternatives considered:**
- **Adzuna / Jooble:** free and official, but they don't include LinkedIn or Naukri jobs.
  Could be added later through the same `Lister` shape.
- **SerpApi Google Jobs:** same data as JSearch, costs more.
- **Scraping Naukri or LinkedIn directly:** against their terms. Not doing it.

## What the user gets

1. A new source, **"Job boards (via Google)"**, in the company list. It is off until an
   API key is set.
2. Its jobs appear in Openings next to the careers-site jobs:
   - each shows the real employer;
   - each shows a **"via LinkedIn / Naukri / …"** label;
   - each links straight to the application page.
3. A new **Freshers** filter that works for every source: entry or intern level, or the
   description says 0–1 years / freshers / no experience.
4. The admin page shows **credits used this month and the monthly limit**. A sync never
   goes over the limit.

---

## Phase 0: probe with real data (go / no-go)

No app changes. Uses about 20 of the free 100 credits.

- **`scripts/jsearch_probe.py`:** runs about 10 queries × 2 pages with `country=in&date_posted=week`.
  - Example queries: "graduate engineer trainee", "management trainee", "fresher software engineer in Bengaluru", "business analyst fresher MBA", "MBA fresher marketing", "campus hiring 2026", "associate consultant fresher", "data analyst fresher in Pune", "sales trainee MBA", "GET mechanical".
  - It runs each query **with and without** `job_requirements=no_experience`, to see how much Google's filter keeps and how much it drops.
- **Stores** every raw response in `backend/tests/fixtures/jsearch/`, to use as test fixtures. API keys are never stored.
- **Reports** to `docs/research/jsearch-probe.md`:
  - jobs per query, and how many are unique;
  - which sites they come from (LinkedIn / Naukri / Indeed / foundit / company site / other);
  - for each field (posted date, city, description length, apply link, `job_required_experience`), how often it is present;
  - how many are fresher jobs, judged by reading 50 by hand and comparing with our classifier;
  - overlap with employers already in `companies.toml`;
  - whether `job_description` is the full text or cut short.

**We build Phases 1–4 only if all of these hold:**
- at least 5 relevant India fresher jobs per query on average;
- at least 30 % from Naukri or LinkedIn;
- a posted date on at least 90 % of jobs;
- usable descriptions (median over 500 characters).

## Phase 1: connector

It fits the existing per-company pipeline: **one config entry, the "feed", holds many
queries**. Syncs, the `opening_fetches` rows, timings, "Check now", enable/disable and
failure isolation all work without new code.

### Config: `backend/app/openings/config.py`, `companies.toml`
- Add `"jsearch"` to `Source`. `_REQUIRED["jsearch"] = ("queries",)`.
- New optional `Company` fields:
  - `queries: tuple[str, ...]`
  - `date_posted: Literal["today", "3days", "week"] = "week"`
  - `pages_per_query: int = 1` (1–5)
  - `fresher_only: bool = True`, which sends `job_requirements=no_experience,under_3_years_experience` (Phase 0 decides the default)
- In `companies.toml`, one entry with `enabled = false`, `key = "jsearch-india"`,
  `name = "Job boards (via Google)"`, `sector = "Job boards"`.

### Fetcher: `backend/app/openings/sources.py`
- **`PoliteClient.request(..., headers=)`:** extra headers, so the key travels only as
  `x-api-key`. Never put it in the URL: `http_trace` records some query params.
- **`Posting`:** add `employer: str | None` and `publisher: str | None`.
- **`async def jsearch(company, http, window)`**, for each query and page:
  - **Job id:** `external_id = job_id`. Duplicates across queries are dropped by `_newest`.
  - **Employer:** `employer = employer_name`, `publisher = job_publisher`.
  - **Link:** `url` is the first `apply_options` entry with `is_direct`, else `job_apply_link`.
  - **Location:** `location` is "city, state, country" from `job_city`, `job_state` and `job_country`, or "Remote" when `job_is_remote`.
  - **Dates:** `posted_at` from `job_posted_at_datetime_utc`, else `job_posted_at_timestamp`. A job with no date is skipped, as other sources do.
  - **Details:** `description = job_description`; `employment_type` from `job_employment_type`; `raw` = the whole item.
  - **Not complete:** returns `complete=False` every time. A search never sees every job, so jobs are **never auto-closed**. They drop out of the list after the 7-day window.
  - **Pages:** stops early when a page returns under 10 results or no `cursor`.
  - **Retries:** at most 1 for this source (`PoliteClient(retries=1)`), since every retry may cost a credit.
- Register `jsearch` in `LISTERS`. No `DETAILS` entry: `/job-details` costs a credit
  per job, so it isn't used unless Phase 0 shows descriptions are cut short.
- The field names above come from JSearch's older responses. **Phase 0 confirms them
  against real `search-v2` output before the code is written.**

### Storing: `backend/app/services/openings_service.py`
Today one source entry is one employer, so `company_key = company.key` everywhere. A job
board feed has many employers:
- **`store()`:** for `source == "jsearch"`, set:
  - `company_key = f"jsearch:{slug(p.employer)}"[:64]`
  - `company = p.employer`
  - `sector = "Job boards"`
  - add the publisher to the stored values.

  The company facet and filter then show real employers, and the unique constraint `(company_key, external_id)` stays correct.
- **Already-described check (line ~355) and close step (~499):** they filter on
  `company_key == company.key`. For jsearch:
  - match `source == "jsearch"` instead;
  - skip closing, which `complete=False` already does.
- **`_visible()`:** keep a job if `source == "jsearch"` **and** the feed is enabled and
  it is inside the window. Currently only `company_key in enabled` is checked.
- **Same job from both sources:** if `slug(employer)` matches an enabled careers-site
  company's name, drop the job. The careers-site copy has better data. Phase 0 shows
  whether we need extra aliases ("Tata Consultancy Services" = "TCS").

### Database (migration `0022`)
- `openings.publisher TEXT NULL`: "LinkedIn", "Naukri.com", … (NULL for careers sites).
- Test the migration step by step with explicit revision ids (`upgrade 0022`,
  `downgrade 0021`), not `-1`.

### Settings: `backend/app/core/config.py`, `.env.example`
- `jsearch_api_key: SecretStr | None = None`. With no key, the feed is skipped with
  `error_code="no_api_key"` and makes no request.
- `jsearch_monthly_requests: int = 100`, the hard monthly limit (Phase 2).

### Tests
- **Unit:** parse the real fixture from Phase 0 (dates, location, apply link choice, missing fields).
- **Integration:** a sync with a mocked `httpx` client (tests already swap `make_http`):
  - employers become separate companies;
  - a duplicate of a careers-site company is dropped;
  - jobs show up in the list and facets;
  - nothing gets closed;
  - the key appears in no recorded `api_calls` row.

## Phase 2: request budget and schedule

Every request costs money, so the feed must not follow the 12-hour auto-sync blindly.

- **Usage this month:** `SUM(opening_fetches.requests) WHERE source='jsearch'` since the
  1st of the month (the counts are already recorded).
- **Before reading:**
  - work out the requests needed (`queries × pages_per_query`);
  - if the total would pass `jsearch_monthly_requests`, skip with
    `error_code="over_budget"`, without calling the API.
- **Status:** a skip is not a failure. Add a `"skipped"` status to
  `OPENING_FETCH_STATUSES`; this changes the check constraint in the same migration 0022.
- **Spacing:** new setting `jsearch_min_hours = 24`. A sync started sooner leaves the
  feed out. "Check now" by an admin ignores this, but not the budget.
- **Admin company page** (`CompanyForm.tsx`, `opening_companies_service.py`):
  - the source list gains `jsearch`, with a box for queries (one per line);
  - shows "Credits this month: 42 / 100";
  - "Test" runs one query, 1 page.
- **Budget examples:**
  - Free tier: 3 queries × 1 page, once a day = about 90 a month.
  - $25 plan: 20 queries × 2 pages, twice a day = about 2,400 a month.

## Phase 3: Freshers filter (all sources)

The goal is fresher jobs, and today that is only partly visible: the `entry` and `intern`
levels match titles only.

- **Column `openings.fresher: BOOLEAN NULL`**, set in `derive()`. True when any of these hold:
  - the level is `intern` or `entry`;
  - JSearch's `raw.job_required_experience` says no experience, or 12 months or less;
  - the description matches the new `[fresher]` patterns in `roles.toml`, e.g.:
    - `0\s*(?:-|–|to)\s*[12]\s*(?:yrs?|years?)`
    - `freshers?\s+(?:can|may|are eligible to)\s+apply`
    - `no (?:prior )?experience required`
    - `(?:20(?:25|26|27))\s+(?:batch|pass[- ]?outs?)`
    - `graduate engineer trainee`
    - `management trainee`

  False when the level is `senior`, `mid_manager` or `leadership`. NULL when there is no description.
- **More `entry` title patterns:** "graduate engineer trainee", "management trainee",
  "\bGET\b", "sales trainee", "associate - fresher". Check each on real titles before
  adding: "GET" and "MT" are short and can match the wrong thing.
- **Migration 0023**, then `make openings-rederive`. Check on real stored openings: count
  of `fresher` true / false / NULL, and read 30 by hand.
- **UI:** a **Freshers** filter chip next to MBA / track filters, and a "via Naukri"
  label on job-board openings. Both use existing design-system components (Paper & Ink),
  with no explanation text.

## Phase 4: docs and measurement

- **ADR-0017** "Openings from job boards through JSearch": why a paid aggregator now,
  the budget rule, never auto-closing, the employer-as-company rule, and the risks.
  Update ADR-0012's "Consequences" to point at it.
- **`make timings`:** the feed's duration and requests already show up as an
  `opening_fetches` row. Add credits used this month.
- **`docs/PROJECT_LOG.md`:** an entry for each phase, covering what changed, why, what
  was checked and the commit.
- **`.env.example`:** add `JSEARCH_API_KEY`, `JSEARCH_MONTHLY_REQUESTS` and `JSEARCH_MIN_HOURS`.

## Files touched

| File | Change |
|---|---|
| `scripts/jsearch_probe.py` | new (Phase 0) |
| `backend/app/openings/config.py` | `jsearch` source, new Company fields |
| `backend/app/openings/companies.toml` | the feed entry (disabled) |
| `backend/app/openings/sources.py` | headers in `PoliteClient`, `Posting.employer/publisher`, `jsearch()` |
| `backend/app/openings/roles.toml` | `[fresher]` patterns, more `entry` titles |
| `backend/app/openings/classify.py` | fresher result |
| `backend/app/services/openings_service.py` | employer company key, visibility, budget check, `derive()` fresher |
| `backend/app/services/opening_companies_service.py` | credits used, jsearch fields |
| `backend/app/db/models.py` + migrations 0022, 0023 | `publisher`, `fresher`, `skipped` status |
| `backend/app/core/config.py`, `.env.example` | key, budget, spacing |
| `backend/app/schemas/openings.py`, `frontend/openapi.json` | publisher, fresher, credits |
| `frontend/src/features/openings/*` | Freshers filter, "via" label, queries box, credits |
| `backend/tests/...` | fixtures, unit + integration tests |
| `docs/adr/0017-…`, `docs/PROJECT_LOG.md` | docs |

## Security and terms

- The key goes only in a header. It is a `SecretStr` and never logged, recorded or
  shown in the UI.
- Each job keeps its publisher and links to the original posting. We don't present
  job-board text as our own.
- **Read OpenWeb Ninja's terms before going live**, in particular whether showing
  descriptions on a public page (the candidate board) is allowed. If not, show only the
  title, employer and link on the board.

## Decisions needed before Phase 1

1. **Free or paid plan?** Free allows about 3 queries a day, which is enough for a demo.
2. **Which queries and cities?** The placement team's target roles are the starting list.
3. **On the candidate board:** full description, or title + link only (depends on the terms)?
