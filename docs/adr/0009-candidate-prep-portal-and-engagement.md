# ADR-0009: Candidate prep portal and engagement tracking

- **Status:** accepted, 2026-11-24. This is ADR-0008's Phase 2 (a candidate portal reached by an invite link), with activity tracking added.
- **Request:** for each candidate's application, track every click on the page, the videos watched and the time spent, and give recruiters a drill-down.
- **Decided with the user:**
  - Build the portal now, with tracking built in.
  - Videos play inside the page, so watch time can be measured.
  - Drill-down at three levels: the job, the candidate list and the candidate page.
  - The page tells the candidate that their activity is shared.

## Decisions

### 1. One private link per application, hashed, expiring and revocable
- **Storage:** `prep_invites` has one row per job candidate. As with sign-in sessions, only the token's SHA-256 is stored. A database leak therefore gives no working links.
- **Showing the link:** it appears once, when it's made. "New link" replaces it and the old link stops working. "Turn off" revokes it.
- **Expiry:** links expire after `PREP_INVITE_DAYS` (default 30).
- **Rejected:** storing the token in plain text so the link could be copied again later. It's more convenient, but ADR-0008's plan required hashing.
- **Not interchangeable with sign-in:** the link sets no cookie and gives no recruiter access. A session token isn't a valid link either. Both directions are tested.

### 2. The portal has its own response shape
- `PortalView` / `PortalPack` contain the job title, company, first name and the material only.
- They contain no:
  - score, verdict or screening flags
  - other candidates
  - recruiter details
  - source notes, errors or refresh timing
- A separate shape (rather than the recruiter's `PrepPack` with fields blanked) means a new recruiter field can't leak by accident. The first version blanked the fields, and a test that checks the JSON keys caught it.
- The "Not this company?" control isn't passed to the portal view.

### 3. "Opened" means the page's script ran, not that the link was fetched
- Email and chat link scanners fetch links automatically. `GET /portal/{token}` therefore records nothing.
- The page sends an `open` event once it runs.

### 4. What is recorded (`prep_visits`, `prep_events`)
- **Visit:** one page load, with its id made by the page. It stores active seconds, the device (phone, tablet or desktop, from the screen width) and the user agent.
- **Events:**

  | Event | What it records |
  |---|---|
  | `open` | The page ran its script |
  | `active` | Seconds the page was visible and the candidate did something in the last minute, or a video was playing |
  | `section` | Seconds of attention per section (see 5) |
  | `click` | Any button or link, by its label |
  | `link_open` | An external link other than an article |
  | `news_open` | An article opened |
  | `news_return` | Seconds away from the page after opening an article: a rough reading time |
  | `video_play`, `video_pause`, `video_end` | The player's state changes |
  | `video_watch` | Seconds played and the furthest position reached |

- **Reporting:** the page reports every 15 s. It uses `navigator.sendBeacon` when hidden or closed. A failed report is kept and sent with the next one.

### 5. Section time follows attention, not just the middle of the screen
- The first version gave each second to the section under the middle of the screen.
- **Live check:** the DevOps pack fits on one 900 px screen, so one card received all 51 s even while a video in another card was playing.
- **Rule now:**
  - a playing video's section first
  - otherwise the section under the mouse, if it moved in the last 10 s
  - otherwise the section nearest the middle of the screen (gaps between cards included)
- **Re-run:** 39 s for the video section and 12 s for the article section, which matches what the script did.

### 6. The server doesn't trust the page
- **Timestamps:** event times are re-based on the server clock as `now − (sent_at − event.at)`, so a wrong device clock doesn't matter. This was tested with a clock a year ahead.
- **Seconds:** clamped per report (120 s; 1 h for time away). A visit's active time never exceeds its wall-clock length plus 60 s.
- **Item names:** videos and articles are named from the server's `prep_resources` row for that job. An id from another job is dropped, and titles and URLs are never taken from the page.
- **Duplicates:** event ids are stored once (`ON CONFLICT DO NOTHING`), and only newly stored `active` seconds are added to the visit. A retried report doesn't count twice.

### 7. YouTube's IFrame Player API, on youtube-nocookie.com
- The API is loaded from youtube.com only when a candidate first plays a video.
- The player reports play, pause and end; the page polls the position every second.
- Watch time counts the seconds the player was in "playing". "Furthest point" is the maximum position divided by the video's length (from the Data API).
- If the player fails, the page shows a "Watch on YouTube" link instead.
- **Checked live:** headless Chromium 131 played a real public video. It recorded 38 s watched and 6 % reached, matching about 38 s of playback.

### 8. Drill-down
- **Job** (Interview prep tab, at the top):
  - links sent, opened, and watched or read
  - total time on the page
  - each candidate's activity, linking to the candidate page
  - where the time went
  - most-watched videos and most-read articles
- **Candidate list:** a line under each candidate (time, videos, articles, last active) and a "Sort by prep activity" switch.
- **Candidate page:**
  - the link controls
  - totals, time per section, and each video (time watched, how far, finished)
  - each article (opens, time away)
  - every visit as a timeline of what was done

## Not done yet / open
- **Videos in real packs:** they still need `YOUTUBE_API_KEY` (ADR-0008). The live check used one public video added by hand and removed afterwards.
- **Sending the link:** the recruiter copies it and sends it themselves; there's no email delivery yet.
- **Privacy:** there's no retention limit on events yet. Deleting the job or the candidate's application deletes them. The notice wording should be reviewed for the regions you hire in (for example GDPR).
- **Article reading time:** this is time away from the page. It can't see whether the article was actually read.
- **Rate limiting:** report endpoints have none yet. The clamps in 6 bound what a forged report can add.
