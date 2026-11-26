# ADR-0014: Openings keep everything the site says, in one shown format, with explicit state rules

- **Status:** accepted, 2026-11-26. Builds on [ADR-0012](0012-job-openings.md) and [ADR-0013](0013-company-list-and-roles.md).
- **Requests:**
  - store every piece of data a site gives, even if not shown yet (e.g. a Workday job's closing date);
  - let anyone on the team add an opening by hand and publish it;
  - consistent data formats;
  - maintainable, debuggable code;
  - correct state changes;
  - progress shown wherever work takes time, with busy states that look the same everywhere.

## Decisions

### 1. Keep what the site returned; derive the rest in one place
- **Raw data:** `openings.raw` holds the list entry exactly as the source returned it, replaced on every read. `openings.raw_detail` holds the opening's own page, read once. `location_raw` keeps the site's own location words. Both JSONB columns use `none_as_null`, so "not read yet" is SQL NULL, never a JSON `null` (a JSON null had made "already read" checks true and let a list re-read wipe a stored page; caught on real data and now tested at SQL level).
- **Parsed from the page:**
  - the closing date (`closes_at`) from Workday `endDate`, Oracle `ExternalPostedEndDate` and SuccessFactors `validThrough`. A bare day means open all of that day.
  - the exact posted date, from Workday `startDate` (its list only says "Posted 3 Days Ago"), Oracle and SuccessFactors.
  - the job type.
- **SuccessFactors pages** are now read once too, for those dates. Greenhouse, Lever, Ashby, SmartRecruiters and amazon.jobs give no closing date.
- **`derive()`** (`openings_service.py`) is the one function that sets the shown location, `cities`, the job type, role family, tracks, level and MBA mention from stored fields. The sync, an opening's page being read, adding or editing by hand, and `make openings-rederive` all call it, so they can't drift. `rederive` reads no site.

### 2. One format for what sites write many ways (`app/openings/normalize.py`)
- **Cities** are listed in `companies.toml` (`[[region.city]]`: name, state, aliases). The same list decides whether a location is in India.
  - A location names a city when it contains the name or an alias. The longest match wins ("Navi Mumbai" is not also Mumbai), and "Hosur Road" is a street, not Hosur.
  - Shown as "Bengaluru", "Bengaluru, Pune", "… +2 more" or "Pune or remote".
  - Text with no listed city is tidied: country, state codes and PINs dropped, one case style.
  - Workday's "2 Locations" falls back to the city in the job's link until its page is read.
- **Job type** is one of Full time / Internship / Contract / Part time, or not stated. An intern-level title with no stated type counts as Internship.
- **Real data result (2,253 openings):**
  - 2,065 have a city; the rest say "India" or "Several locations".
  - Job types went from 7 spellings to 3 values.
  - New spellings are a config edit plus `make openings-rederive`.

### 3. State: one rule per change
- **Re-reading a site:**
  - the list's fields are taken as they are now;
  - what the opening's own page gave (exact posted date, closing date, fuller location, job type, description, link) is kept until the page is read again;
  - seen again means open again.
- **Closed** is decided in one place, `closed_reason()`:
  - `gone_from_site`: a complete read no longer shows it;
  - `closed_by_team`: added by hand and closed;
  - `past_closing_date`: worked out on read, never written.
  - A check constraint keeps `closed_at` and `closed_reason` set together.
- **Openings added by hand** (`source = "manual"`, `company_key = "manual:<company>"`):
  - Any team member adds one. Only who added it, or an admin, edits, closes or reopens it (403 otherwise). Openings from sites can't be edited.
  - They stay until their last day to apply, not the 7-day window.
  - Editing never reopens. Reopen is its own step and needs a last day still ahead.
  - Publishing a closed opening is refused (409 `OPENING_CLOSED`); unpublishing always works.
- **Logs:** `opening_added`, `opening_edited`, `opening_closed` and `opening_reopened` record the opening and user ids.

### 4. Debugging
- **`make opening id=<id or URL>`** prints one opening's stored columns, why it is closed, and the raw list and page data.
- **Sync progress:** `opening_syncs.companies` is set when a sync starts, and `companies_done` counts companies read so far.
- **Re-deriving** is safe to run any time and reports what changed, per field.

### 5. Busy and progress look the same everywhere (frontend)
- **`Button pending`** disables the button, turns its icon into a spinner and shows "Saving…"-style text. Every action button in the app uses it.
- **`ProgressBar` / `WorkInProgress`** give a real count where one exists (sync "34 of 70 companies", scoring "3 of 8 scored") and a sliding bar otherwise:
  - reading a job description;
  - scoring one resume;
  - Check now;
  - gathering prep material;
  - uploading;
  - loading a candidate-page description.
- **Optimistic Publish** shows the server's refusal and is corrected when the server answers.

## Consequences
- **Storage:** about 3 KB of raw JSON per opening, roughly 10 MB a year at today's volume.
- **Sync requests:** reading SuccessFactors pages adds about 140 requests to a full sync, within the per-company cap (`openings_descriptions_per_company`).
- **New derived fields** need code in `derive()` and a `make openings-rederive`; no site has to be read again.
