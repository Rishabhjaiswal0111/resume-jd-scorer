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
  - **Since 2026-11-26** the budget counts `search.list` rows in `api_calls` ([ADR-0011](0011-api-call-tracing-and-youtube-retention.md)), which covers every search whatever made it.
  - **The first key's project had "Queries per day" (used by `videos.list`) at 0,** so every details check was refused. A key from another project replaced it the same day and works (see Checked).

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

- **First real run (2026-11-26, new key, demo DevOps job):** 15 videos shown, 3 per topic, and 54 results dropped: 14 `too_short`, 13 `few_views`, 9 `too_old`, 7 `off_topic`, 7 `not_interview`, 2 `category_24`, 2 `clickbait_punctuation`.

## Not verified / open
- **Real YouTube results:** one real run so far (above). As more jobs run, check `make timings` → "dropped (youtube)" to see whether a rule drops too many good videos. Watch especially `off_topic` for skills with other names (PostgreSQL vs "Postgres") and `category_*`.
- **Word lists** are English only and deliberately short. Hiding and reports catch what they miss.
- **AI check:** an AI review of titles (one Haiku call per JD) is still a later option.

## Amendment (2026-11-27): rules v4 — English, professional, ranked; searches for MBA roles

**Why.** The 23 videos stored for 3 real jobs under v2 included:
- emoji and salary-bait titles ("🚀 …", "Crack a 31 LPA Package 🚀")
- typo-ridden uploads from tiny channels
- course-seller SEO titles
- Hindi-audio videos with English titles (`relevanceLanguage=en` is only a hint)

The "Management Trainee - Sales (MBA 2027)" job got no skill videos at all, because its rubric lists no hard skills.

**Rules (app/prep/content.py, `RULES_VERSION = 4`):**
- **English:** YouTube's `defaultAudioLanguage` / `defaultLanguage` win when set. Otherwise the video is dropped for a non-Latin title script, a title naming another language ("in Hindi", "Hinglish"), or a description stating one.
- **Professional:** no emoji, hashtags, salary bait ("31 LPA", "CTC") or fake-bold Unicode in the title.
- **Reach:** 4–90 minutes, at least 5,000 views, and a channel with at least 10,000 subscribers (`channels.list`, 1 unit per 50 channels; unknown or hidden counts don't drop a video).
- **Ranked:** what is kept is ordered by reach, channel size, a 5–30-minute length and recency, with YouTube's order as a tiebreak.

**Searches (app/prep/queries.py):**
- **Experience areas as topics:** when a rubric has fewer than 2 hard skills, its experience areas ("retail sales", "dealer management") become topics.
- **HR round:** every job adds one shared "HR interview questions and answers" search, cached once for all jobs.
- **Company interviews:** "<company> interview experience" for jobs with a company. These are past candidates' own accounts of the GD, PI and RM rounds, so they come from small channels. They get lower reach limits (1,000 views, 1,000 subscribers) and count placement words (selection, campus, round, GD, PI) as interview words. Because small channels rarely state their language, English audio must be stated for these.

**Checked on live YouTube (2026-11-27):**
- **Sales MT job:** 6 videos kept. Drops included 13 Shorts, Hindi-audio uploads, emoji titles and tiny channels.
- **Kept videos:** Simplilearn, upGrad and CareerGuide HR and role videos.
- **Company searches:**
  - "Asian Paints interview experience": 14 candidates' accounts were all dropped under the general limits. Under the company rules 2 are kept; 6 were dropped as `language_unknown`.
  - "AstraZeneca interview experience": 2 kept.

**Open:**
- Language can't be checked when YouTube says nothing; it's inferred from text.
- Experience topics such as "channel sales" may still find nothing English and professional (live: 0 kept). That's acceptable: nothing beats something poor.

## Amendment (2026-11-27): skill news only for named tools

**Decision:** a key skill gets news only when it names a tool or technology: the topic has a capital letter and no "&" (`news_worthy` in `app/prep/queries.py`). The rule applies when searching and when showing, so packs gathered earlier are corrected without a refresh.

**Evidence:** all 38 stored skill-news headlines, checked by hand.
- Named tools (SQL, Kubernetes, Terraform, Salesforce, …): 29 of 29 on topic.
- Business phrases: 0 of 9 useful. "consumer insights" gave a toenail-fungus review, "P&L" a railway strike and a mortgage pitch, and "management consulting" market-size reports.

**Trade-off:** MBA roles lose skill news, including the few borderline-useful items such as retail-sales figures. Their company news and videos are unchanged.
