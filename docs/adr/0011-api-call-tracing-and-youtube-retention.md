# ADR-0011: Every outside call is traceable; YouTube data is re-checked within 30 days

- **Status:** accepted, 2026-11-26.
- **Requests:**
  - "make sure every api call is traceable, so that we know where our api calls are going, from whom and all"
  - keep the YouTube links permanently without breaking YouTube's storage rule (below)
- **Starting point:**
  - Model calls already had a ledger (`llm_calls`), but it didn't record who or why.
  - Every other outside call (YouTube, Google News, Wikidata / Wikipedia, careers sites, OpenRouter prices) left no per-request record. The only traces were counters such as `prep_fetches.yt_units`.

## Decisions

### 1. One row per outside request: `api_calls`
- **How:** an httpx transport wrapper records each request after its answer (`app/core/http_trace.py`). Every outside client is built with `traced_client()`:
  - the prep gatherer
  - the openings syncer and opening pages
  - the company-settings test
  - the OpenRouter price lookup
- **What a row holds:**
  - service and operation (`youtube` / `search.list`, `google_news` / `rss_search`, `wikimedia` / `wikidata:wbsearchentities`, or the careers-site host)
  - status code, and an outcome: `ok`, `http_404`, `timeout`, or Google's reason such as `quotaExceeded`
  - duration and YouTube quota units
  - a few harmless parameters: the search text, and how many video ids
- **The API key is never stored:** only the path and named parameters are kept, never the query string. Checked on real rows: the key appears in none.
- **Writing a row:** each row is written in its own short transaction after the answer. A failure to record is logged and never breaks the call. No transaction is held during the call (ADR-0007).
- **Model calls** keep their own ledger (`llm_calls`, one row per attempt), now with the same trigger, user and job columns.

### 2. Who and why travel with the work (`app/core/call_context.py`)
- **How it's carried:** a ContextVar holds the trigger, user, job, prep gathering, origin and extra ids. asyncio tasks copy it, so a background sync started from a request keeps the request's user.
- **Where it's set:**

  | Where | Trigger | User |
  |---|---|---|
  | Any signed-in request (`deps.current_user`) | `request` | the signed-in user |
  | Reading a JD (worker) | `jd_parse` | the job's owner |
  | Scoring a resume (worker) | `scoring` | the job's owner |
  | Prep gathering (worker) | from `prep_fetches.trigger`: `jd_ready`, `refresh`, `company_changed` | from `prep_fetches.requested_by` (new) |
  | 30-day video re-check | `recheck` | none (system) |
  | Openings sync | `openings_sync` | whoever started it (`opening_syncs.started_by`) |
  | One opening's page | `opening_detail` | the signed-in user |
  | Company-settings test | `company_test` | the signed-in user |
  | CLI | `cli`, `price_lookup` | none |

- **Gaps show up:** a call with no context is recorded as `unknown`, and the report lists these under "Not attributed". None are expected; the tests check this.

### 3. The report: `make api-calls`
- **Filters:** `days`, `service`, `user` (email), `job` (id) and `trigger`.
- **Sections:**
  - calls per service and operation
  - who and why
  - by job: requests, YouTube units, model calls and cost
  - YouTube quota today, by Pacific day
  - model calls
  - not attributed
  - the latest requests
- **Daily search budget:** now counted from `api_calls`. It counts every `search.list` request, including searches from gatherings that failed.
- **Retention:** rows are kept `API_CALLS_KEEP_DAYS` (365).

### 4. YouTube data: kept at most 30 days unless refreshed
- **The rule:** YouTube's Developer Policies (III.E.4, read 2026-11-26) allow API data fetched with a key to be stored for at most 30 calendar days, after which it must be refreshed or deleted. Statistics such as view counts are named explicitly.
- **Links:** the policy says nothing specific about video IDs or links. By its definition of "API Data" they're covered too, so links are kept by refreshing them, not by assuming an exception. Only YouTube can confirm (the API audit form).
- **What we do:**
  - `prep_resources.checked_at`: when the source last confirmed the item. A reused search keeps the original time, so reuse never makes data look fresh. Existing rows were backfilled from the time their search ran.
  - **Re-check** (`app/services/prep_recheck.py`): the worker looks every `PREP_RECHECK_POLL_MINUTES` (60).
    - **What's checked:** a gathering in use (a job's latest ready pack, or the one approved for candidates) whose videos are `PREP_VIDEO_RECHECK_DAYS` (25) old.
    - **How:** one `videos.list` call per 50 videos (1 unit), from the general quota. **No search.**
    - **Kept videos** get their current title, length and views.
    - **The content rules run again.** A video now removed, private or age-restricted is deleted and logged as `recheck:<reason>`.
    - **Refused re-checks** are retried after `PREP_RECHECK_RETRY_HOURS` (6). Days 25–30 leave room for several tries.
  - **Expiry** (same worker step, also `make prep-recheck`):
    - **Not renewed within 30 days:** the video is deleted, whether its pack is no longer in use or YouTube kept refusing. Packs never show such a video, even before it's deleted.
    - **Searches:** a stored search with a deleted video is not reused. The next gathering searches again.
  - **Copies of titles** in hidden items, reports, engagement events and the drop log are renewed from a checked row, or replaced by "YouTube video", once 30 days old.
- **Cost:** about 1 unit per job per month, with no searches. Searching is still the expensive part, and it still happens once per search.

## Checked
- **Integration tests:**
  - **Tracing:**
    - one row per request
    - trigger, user, job and gathering on every row
    - the key is never stored
    - refusals are recorded as `quotaExceeded`
    - Refresh is attributed to the recruiter
    - openings syncs are attributed to whoever started them
    - LLM rows carry the trigger, user and job
  - **Re-check:**
    - only `videos.list` is called, with trigger `recheck`
    - the title and views are renewed
    - an age-restricted video is deleted and logged
    - the same JD elsewhere still reuses the searches
  - **Refused re-check:**
    - retried 6 h later, with no calls in between
    - at 31 days the videos are deleted and the hidden item's title is replaced
    - the next gathering searches again
  - **Proving the tests bite:** with the re-check's delete broken on purpose, the tests fail.
- **Unit tests:** request classification, Google error reasons, and how the context narrows and restores.
- **Real app (dev database):** a Refresh on the demo DevOps job, made as `demo@jdscorer.app`, gave 8 rows, all attributed to `refresh` / demo / DevOps Engineer:
  - 5 `search.list`: OK
  - 2 Google News: OK
  - 1 `videos.list`: `quotaExceeded`
  - This confirms the project's "Queries per day" quota is 0.
  - The key was in none of the rows.
- **Real app, every trigger:**
  - **A temporary account** gave `jd_ready`, `company_changed` and `jd_parse`, each with its user.
  - **The admin** gave `company_test`, `openings_sync` and `opening_detail`.
  - **The CLI** gave `price_lookup`.
  - **The re-check** gave `recheck`: refused by YouTube, retried 6 h later, and the video was deleted after 30 days.
  - **Attribution:** no `unknown` rows.

## Not verified / open
- **The re-check against real YouTube:** it hasn't run on a real 25-day-old video yet; the first real videos were stored on 2026-11-26.
  - **Old key:** its project had "Queries per day" at 0, so `videos.list` was refused.
  - **New key, from another project, the same day:** `videos.list` works, so the re-check's call is available.
- **No admin page yet:** the report is CLI only.
- **Calls not on the request path** (application startup, Alembic) are not outside calls and aren't recorded.
