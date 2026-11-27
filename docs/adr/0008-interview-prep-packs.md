# ADR-0008: Interview-prep packs (news and YouTube for each job)

- **Status:** accepted, 2026-11-24. Phase 1 (gathering, plus a recruiter tab) is built. Phase 2 (a candidate portal reached by invite link) is built, with activity tracking: see [ADR-0009](0009-candidate-prep-portal-and-engagement.md). Phase 3 (focus areas for each candidate) is planned.
- **Goal:** help candidates prepare for the interview. For each job, gather recent news about the company, recent news on the role's key skills, and YouTube videos of interview questions for the role and those skills.
- **Decided with the user:**
  - who sees it: a candidate portal (Phase 2)
  - what it covers: one pack per job first, then each candidate's gaps
  - sources: the YouTube Data API and Google News RSS
  - relevance: rules first, with an LLM re-rank later

## Decisions

### 1. Sources: Google News RSS (no key) and the YouTube Data API v3 (free key)
- **Checked live (2026-11-24):**
  - Google News RSS answers without a key and returns dated items for every kind of role.
  - The YouTube API answers 403 without a key. Search costs about 100 units a call against a default of 10,000 a day, so roughly 100 searches a day.
  - dev.to and Hacker News Algolia also work without a key, but cover tech roles only.
- **Rejected:** Serper and Brave as a single paid source. Each works, but adds a third-party Google scraper or a paid plan before the feature has proved itself. The provider code is one small class per source, so either can be added later (for "how to prepare" articles).
- **Risk:** Google News RSS terms for commercial use need a review before production. The source can be swapped.

### 2. Queries come from rules, not an LLM (`app/prep/queries.py`)
- Topics are up to 4 key hard skills: must-have or preferred, high importance first.
- YouTube:
  - `"{role} interview questions"`
  - `"{skill} interview questions"` for each topic
- News:
  - Company: `"{company}" ("{industry}" OR company OR CEO) when:90d`
  - Skills, for the top 2 topics: `"{skill}" (role words OR the job's other skills) when:30d`
- The rules come from live runs. Precision is "on topic" as judged by Claude Code, not by recruiters.

  | Rule | Live result |
  |---|---|
  | A bare word drifts | "Snowflake" returned a zoo polar bear; "Stripe" returned obituaries |
  | Generic context (`industry OR trends`) | "React" matched "leaders react to …"; "Python" matched a shoe print |
  | Newest-first ordering | Put sports headlines on top, so Google's relevance order is kept |
  | First full run | Skill news 6 of 11 on topic (55 %) |
  | Other skills as context, plus a headline filter for everyday words | Top 3 for every topic: 30 of 30 on topic |

- **Headline filter:** a skill that is also an everyday word must appear in the headline together with another job skill or a role word. Those skills are a curated list (`AMBIGUOUS_TERMS`). A "plain word" regex was tried first and also caught Salesforce, whose 65 results were all on topic.
- **Cost:** recall. Topics with no clear headlines (PRDs, MEDDICC, REST API design) show no news rather than noise. Words such as "React" still depend on the list.
- **Next step:** an LLM re-rank with a one-line "why this helps" note replaces the list. It needs one more model call per job, which is why it waits.

### 3. Gathering is background work, queued in Postgres like everything else
- `prep_fetches` is both the queue row (`queued → fetching → ready | failed`, claimed with `FOR UPDATE SKIP LOCKED`) and the timing record. Each row stores `timings`, `duration_ms`, `yt_units`, `notes` and the error.
- It runs after JD parses and candidate scoring: it has the lowest priority, because no decision waits on it.
- It is queued when a job becomes ready, and when the recruiter changes the company.
- **Refresh:** allowed once every 6 hours per job, otherwise 409 `PREP_REFRESH_TOO_SOON`. This protects the YouTube quota.
- No transaction is held during HTTP calls (ADR-0007).

### 4. One source failing is a note, not a failure
- These become notes on the pack:
  - no YouTube key
  - quota used up or a bad key, which stops further YouTube calls in that gathering
  - Google News 429, which stops the remaining news searches. Live, it answered 429 after about 20 quick searches.
- The page explains each note in plain words.
- A gathering fails (`PREP_SOURCES_UNAVAILABLE`) only when every search failed. The last good pack stays visible.

### 5. Reuse results for the same search: kept for good, asked again only on Refresh
- Results for the same `(provider, query)` from a ready gathering are reused.
- **Changed 2026-11-26, at your request:** the result stays in use permanently. It used to expire after 7 days (videos) or 1 day (news).
  - **Why:** the same JD must not spend credits again, whichever recruiter or candidate opens it.
  - **The only triggers for a new search:**
    - a changed JD. JDs can't be edited, so a changed JD is a new job, and only its new searches run.
    - a new company. Only the company-news searches run; videos don't depend on the company.
    - the recruiter's Refresh, marked `prep_fetches.fresh` (migration 0010), which asks every source again.
- **A Refresh whose search fails** (YouTube quota used up, Google News 429) keeps the stored result for that search, with a note. It no longer replaces a pack that had videos with one that has none.
- **Opening a pack never calls a source:** the candidate portal and the recruiter's tab read the database only. A test counts outbound calls across five visits plus the recruiter views, and finds 0.
- **Content safety and quota accounting:** see [ADR-0010](0010-prep-content-safety.md). Google's quota page now lists a search as 1 unit from a separate 100-a-day bucket, so the "100 units" figure above is out of date.
- **YouTube's 30-day storage rule (2026-11-26):** stored *videos* are still reused for good, but their data is re-checked before 30 days with a details call (no search), and deleted if a re-check doesn't succeed in time. A stored search with a deleted or expired video is no longer reused. See [ADR-0011](0011-api-call-tracing-and-youtube-retention.md).
- **Test settings** set an empty `YOUTUBE_API_KEY`, which overrides `.env`, so tests can never spend real quota.
- "Python interview questions" is common to many jobs. In the test, changing only the company reused 6 of 7 searches and spent 0 YouTube units.

### 6. Company and industry come from jd_parse.v4, and the recruiter can edit them
- `jd_parse.v4` adds `company` (exactly as the JD states it, or `""`; never a guessed client of an agency) and `industry` (1–3 words). Prompts are immutable, so this is a new version.
- The values are copied to the job when the rubric is ready. A COALESCE update means a recruiter's edit is never overwritten.
- Jobs parsed with v3 have no company until the recruiter types one.

### 7. Untrusted content from the internet
- Titles are plain text: HTML entities are decoded, and nothing is rendered as HTML.
- Links must be http(s) and open with `rel="noopener noreferrer nofollow"`.
- Thumbnails are accepted only from `i.ytimg.com`.
- The YouTube key goes in the `X-Goog-Api-Key` header, never in the URL, so an error message can't leak it.
- RSS responses are capped at 2 MB.

### 8. Company profile: Wikidata facts plus a Wikipedia summary (added 2026-11-24, at your request)
- **Request:** "a section of company current info, finances, major KRs, or something which helps the candidate know about the company".
- **Shown:**
  - what the company does: Wikidata's description and Wikipedia's lead paragraph
  - industry, founded year, headquarters, CEO and employees
  - revenue and net income, each with its year
  - stock ticker and exchange
  - website
  - source links
- **"Major KRs":** read as key results and milestones in the news, not internal OKRs. See 9.
- **Source:** Wikidata (CC0) for the facts and Wikipedia (CC BY-SA, linked) for the summary. Neither needs a key. Live: Salesforce gave revenue of US$37.9B and net income of US$6.2B (both 2024) and the ticker CRM. Stripe, which is private, gave HQ, CEO and employees but no finances.
- **Certain or nothing:** a profile is shown only when the item's name equals the company name once legal suffixes are removed, and the item has company facts.
  - "Pinecrest Schools", the fictional demo company, has a real Nigerian namesake with no company facts, so no profile is shown.
  - "Snowflake" is found only through a second search for "Snowflake Inc".
  - The recruiter can still hide a wrong match ("Not this company? Hide"), and changing the company shows profiles again.
- **Dates:** every figure carries its date. Wikidata values can be old (Salesforce's employee count is "as of 2019"), so the page shows "(as of YYYY)" and the line "Figures can be out of date: check the year".
- **Rate limits** (mediawiki.org Wikimedia_APIs/Rate_limits, 2026): 10 requests a minute without identification, 200 with a User-Agent that carries contact info.
  - `WIKIMEDIA_CONTACT`, if set, puts a URL or email you choose into the User-Agent. We never send your account email.
  - Without it, requests are spaced 6.5 s apart. A new company takes about 20 s (4 requests) and runs in parallel with news and videos.
  - A 429 honours `Retry-After` and becomes a note.
  - Profiles are cached per company for 30 days, and "not found" for 7 days (`company_profiles`).
- **Rejected for now:** SEC EDGAR (US filers only, and it requires a contact email in the User-Agent) and paid company-data APIs. Wikidata covers public and large private companies worldwide at no cost.

### 9. Key results news: three themed searches instead of one company search
- **Themes:** "Finances & funding", "Launches & products" and "Leadership & strategy". Each is `"{company}" (theme words) when:180d`.
- The theme words also tie an ambiguous name to the company: `"Stripe" (acquires OR CEO ...)` returns Stripe the company.
- **Live** (Salesforce, Stripe, Infosys): about 25 of the top 27 headlines were results, launches, acquisitions or CEO changes.
- **Cost:** three Google News searches per company instead of one, all cached for a day. In one run Google News answered 429 partway through; the pack still had the first theme plus a note.

## Not yet verified
- **YouTube:** no key yet, so there is no live result quality, durations or quota check. Unit tests use the documented response shapes. Once `YOUTUBE_API_KEY` is set, compare the recorded `yt_units` with the Cloud Console.
- **jd_parse.v4 company extraction:** not run on a real model yet. Manual mode answers it.
