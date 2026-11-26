# ADR-0010: What candidates may see in a prep pack

- **Status:** accepted, 2026-11-26.
- **Request:** make sure candidates never get vague, random, unwanted, misleading or vulgar videos or news.
- **Starting point:** search results are untrusted. YouTube's docs say its strictest setting, `safeSearch=strict`, only "will try to exclude all restricted content" (search.list docs, read 2026-11-26). No automatic filter can guarantee it, so there are several checks, with a person in charge at the end.

## Decisions

### 1. Content rules, each drop recorded (`app/prep/content.py`)
Rules are checked in order; the first that fails names the reason the item was dropped. The reason is stored in `prep_fetches.searches[].dropped`, and `make timings` counts dropped items by reason.

| Rule | Applies to | Reason recorded |
|---|---|---|
| Not in YouTube's answer (removed or private) | video | `unavailable` |
| `contentDetails.contentRating.ytRating = ytAgeRestricted` | video | `age_restricted` |
| `status.privacyStatus` not public | video | `not_public` |
| `status.embeddable = false` (the search also asks `videoEmbeddable=true`) | video | `not_embeddable` |
| `snippet.liveBroadcastContent` is live or upcoming | video | `live` |
| `contentDetails.regionRestriction` excludes `PREP_REGION` | video | `region` |
| Category outside People & Blogs, Howto & Style, Education, Science & Technology | video | `category_<id>` |
| Length under 2 min or over 3 h | video | `too_short` / `too_long` |
| Fewer than 1,000 views | video | `few_views` |
| Older than 4 years | video | `too_old` |
| Adult or profane words (whole words) | video, headline | `blocked_word:<w>` |
| Promises or cheating (leaked questions, guaranteed job, "crack in 5 minutes", proxy interview, fake experience, …) | video, headline | `misleading` |
| Mostly capitals, 3+ emoji, `!!!` | video, headline | `clickbait_*` |
| The title doesn't name the skill (for the role: its main words) | video | `off_topic` |
| The title isn't about interviews or preparation | video | `not_interview` |
| Existing news rules: the headline names the term, a second job term for everyday-word skills, recency | headline | not returned |

- **People & Blogs is allowed:** it's the default category for creator uploads, where most interview-prep channels are. The title and language rules cover it.
- **Unchecked videos are never shown:** if YouTube's details call fails, no video from that gathering is shown ("certain or nothing"). Before this change they were shown without checks.
- **More candidates per search:** YouTube is asked for 25 results per search (same cost) so a good top 3 remains after filtering.
- **The title is the search's own:** a video found by several searches is checked against each search's own result.
- **Rules version:** `RULES_VERSION` is stored with each search. A stored search made under older rules is searched again once, not reused.

### 2. The recruiter has the final say
- **Approval (on by default):** `jobs.prep_review_required`. Candidates see nothing until the recruiter approves the material shown (`prep_approved_fetch_id`). After a refresh they keep seeing the approved version until the newer one is approved too. Switching review off shows candidates the newest pack directly.
- **Hide:** `prep_hidden_items`, by URL, for every candidate on the job. It also applies after a refresh finds the item again, and can be undone ("Show again").
- **Report:** `prep_reports`. A candidate can report an item as not relevant, inappropriate, misleading or doesn't work. Once per candidate and item; the latest reason wins.
  - From then on, that candidate no longer sees the item, on any device.
  - The recruiter sees "Reported by candidates" with counts and reasons, and a Hide button.

### 3. YouTube quota, corrected
- **What the docs say** (determine_quota_cost, read 2026-11-26): `search.list` costs 1 unit from its own "Search Queries" bucket, with a default of 100 calls a day. `videos.list` costs 1 unit per call (up to 50 ids), whatever fields are asked for.
- **What the code assumed:** 100 units per search, out of 10,000.
- **Now recorded per gathering:**
  - searches made (`timings.yt_searches`)
  - units (`yt_units`)
- **Budget:** `YOUTUBE_DAILY_SEARCHES` (default 100) stops searching before Google refuses. Refused calls still cost quota. The day is counted the way YouTube counts it, midnight to midnight Pacific. Searches skipped this way get the note "Today's YouTube search allowance is used up".

## Checked
- **Unit tests:** 47 cases. They cover every rule with deliberately bad titles and videos, and ordinary titles that must pass, such as "Essex" or short capitals like "SQL".
- **Integration tests:**
  - Bad videos ranked first by YouTube are never shown, and each is logged with its reason.
  - The budget stops at the limit.
  - The approval gate holds, including after a refresh.
  - Hidden items stay hidden after a refresh.
  - Reports are recorded, and reported items stay hidden for that candidate.
- **Real browser** (demo DevOps job; screenshots in `var/screenshots/prep-review/`):
  - the candidate saw nothing before approval
  - the recruiter hid an article and approved
  - the candidate didn't see the hidden article, then reported another as misleading, and it disappeared
  - the recruiter saw "1 candidate: misleading"
  - no horizontal scroll at 390 px

## Not verified / open
- **Real YouTube results:** the rules haven't run on real results yet, because the key is still refused ("quota exceeded"). Once it works, check `make timings` → "dropped (youtube)" to see whether a rule drops too many good videos. Watch especially `off_topic` for skills with other names (PostgreSQL vs "Postgres") and `category_*`.
- **Word lists** are English only and deliberately short. Hiding and reports catch what they miss.
- **AI check:** an AI review of titles (one Haiku call per JD) is still a later option.
