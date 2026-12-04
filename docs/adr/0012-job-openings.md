# ADR-0012: Job openings from companies' careers sites

- **Status:** accepted, 2026-11-26.
- **Request:** gather job openings from many portals through one API, for an MBA college in India (demo). Filter them by role, company and track (MBA, engineering, use cases like Business Analyst). The hiring / placement team picks which to **publish**. Candidates see the published ones on a page and apply on the company's careers page. Free sources only, top 50–70 companies, **only openings from the last week**.

## Decisions

### 1. Free sources: each company's own careers site, not job boards
No free API covers LinkedIn / Naukri / Indeed: LinkedIn's jobs API is for partners only, Naukri has none, and scraping either breaks their terms. Paid aggregators (TheirStack, JSearch) were left for later. Instead, each company's careers site is read through the public JSON / RSS that the site itself loads. That gives one internal API over eight source types (`app/openings/sources.py`):

| Source | Endpoint | Description in the list? | Example companies |
|---|---|---|---|
| Greenhouse | `boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true` | yes | Stripe, Razorpay, Okta |
| Lever | `api.lever.co/v0/postings/{site}` | yes | Paytm, CRED, Meesho |
| Ashby | `api.ashbyhq.com/posting-api/job-board/{board}` | yes | Snowflake |
| SmartRecruiters | `api.smartrecruiters.com/v1/companies/{id}/postings?country=in` | no | Bosch, Swiggy, ServiceNow |
| Workday | `POST {tenant}.{pod}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs` | no | Citi, P&G, Unilever, Accenture |
| Oracle Recruiting | `{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions` | short | JPMorgan Chase |
| amazon.jobs | `amazon.jobs/en/search.json?normalized_country_code[]=IND` | yes | Amazon |
| SuccessFactors RSS | `{host}/services/rss/job/?keywords=…` | yes | EY, Deloitte, Capgemini |

Greenhouse, Lever, Ashby and SmartRecruiters publish these as public APIs. The others are the careers sites' own unauthenticated endpoints, read at the rate a person browsing would cause. All were checked live on 2026-11-26.

### 2. Config files, not code (`app/openings/companies.toml`, `roles.toml`)
- **Companies:** 69 companies are enabled across 9 sectors; each has a source, its identifiers and optional `enabled`, `max_openings`, `max_pages` and `assume_region`.
- **Region:** India is the country plus its main cities. A bare `IN` counts only as the last part of a location, so "Indianapolis, IN, US" doesn't count.
- **Roles:** 15 role families (each with tracks `mba` / `engineering`), 6 seniority levels and the MBA/PGDM rule, all as ordered regex patterns.
- **Checking:** both files are validated on load, so a mistake fails loudly. `make openings-check` validates them, and `make openings-rederive` applies edited rules to stored openings.

### 3. Rules, not an LLM, sort openings
About 1,900 titles per sync, so rules keep it free, instant and repeatable. They were tuned on the real titles of the first sync: "Other" fell from 12 % to about 6 %.

### 4. Only the last `OPENINGS_MAX_AGE_DAYS` (7) days
- **Window:** connectors drop older postings, and lists only show openings inside the window.
- **Paging:** Workday lists are not newest first (Accenture mixes ages on every page), so Workday reads up to `max_pages` (15 by default) and filters by date. Amazon and Oracle are loosely date-ordered, so they stop only at a page with nothing inside the window.

### 5. Politeness and failure isolation
- **Pace:** each company's requests go one at a time, 0.4 s apart. Six companies run at once, but only two Workday companies, because Workday returns HTTP 429 across tenants.
- **Retries:** 429, 5xx and dropped connections are retried with backoff (honouring Retry-After).
- **Isolation:** one site failing never stops the rest. Each company's outcome is a row in `opening_fetches`.

### 6. Descriptions are fetched once
Workday, SmartRecruiters and Oracle lists have no description. A sync reads the descriptions of *new* openings (up to 150 per company), so role and MBA filters work on them. Openings already described are never fetched again, and any others load when someone opens them.
- **First full sync:** about 15 minutes and 1,765 requests.
- **After that:** a sync is a few minutes, only new openings.

### 7. Openings are shared data; publishing is per account
- **Openings:** `openings` holds public data, one row per (company, external id).
- **Publishing:** each account has one board (`opening_boards`, with a random link token). Publishing adds an `opening_shares` row.
- **Candidate page:** the public page `/board/{token}` shows only published openings (title, company, location, date, role and level labels, description, apply link). It shows nothing about the account and needs no sign-in.
- **Applying:** candidates apply on the company's own careers page. "Add to Jobs" turns an opening into a normal job, so resumes in the database can be scored against it.

### 8. When it syncs
`make openings` runs a sync by hand. It also runs in the background when the Openings page is opened and the last sync is older than `OPENINGS_AUTO_SYNC_HOURS` (12), and through Refresh, which is allowed at most every `OPENINGS_MIN_SYNC_MINUTES` (10). Only one sync runs at a time (a Postgres advisory lock). A "running" sync older than 30 minutes is treated as crashed.

## Consequences
- **Coverage:** only companies whose careers site uses one of the eight systems. McKinsey, BCG, Bain, Goldman Sachs, Google and Microsoft have their own sites, or rate-limit them (Microsoft), and are not covered. Naukri-only Indian employers need a paid aggregator: that is Global search ([ADR-0017](0017-global-search-jsearch.md)).
- **Cut-off reads:** some reads are partial. Big Workday tenants (Accenture: 34,000 India openings), SuccessFactors feeds (the newest 20 per keyword) and the per-company cap all cut off. Those companies are never auto-closed; others close an opening when a complete read no longer shows it.
- **Unofficial endpoints:** Workday, Oracle, Amazon and SuccessFactors can change without notice. The per-company failure rows in `make openings` and `make timings` show it the same day.
