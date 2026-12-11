# Design system: "Paper & Ink"

References: hiring scorecards (key takeaways, strengths / concerns, colour-coded per-attribute ratings, evidence for every rating, questions for the next round) and clean SaaS UIs (whitespace over boxes, subtle borders, one accent, Inter).

Simple, calm, readable. Every page is built from the shared pieces below; a new page should need **no new colours and few new components**.

## Principles

1. **Calm by default.** Warm off-white paper, white cards, near-black ink. Colour is rare, so it means something.
2. **One accent.** Indigo is the only "brand" colour: primary buttons, the active nav item, focus rings.
3. **Score colours are reserved for scores.** Green / amber / red appear only on scores, outcomes and verdicts, never as decoration.
4. **Content first.** Generous spacing, short labels, numbers in `tabular-nums`, nothing that isn't needed to decide.
5. **Mobile first.** Every view works at 360 and 390 px with no horizontal scrolling; wide tables become stacked cards below `md`.
6. **No admin data on user pages.** Cost and model live in the ledger / CLI / a future admin view.

## Tokens (`frontend/src/styles/globals.css`)

| Token | Use |
|---|---|
| `background` / `foreground` | page paper and ink |
| `card` | surfaces (cards, panels) |
| `primary` | the one accent: main actions, active nav, focus `ring` |
| `secondary`, `muted`, `muted-foreground` | quiet fills and secondary text |
| `accent` / `accent-foreground` | indigo tint for selected states |
| `destructive` | errors and "Not eligible" |
| `score-strong` / `score-medium` / `score-weak` | scores ≥ 75 / ≥ 50 / below, outcomes, verdicts |
| `--radius` 0.75 rem | all corners (`rounded-md/lg/xl` derive from it) |

Font: **Inter** (self-hosted via `@fontsource-variable/inter`, system UI stack as fallback), headings `tracking-tight`, weights 400 / 500 / 600 only. Dark-mode values exist for every token (`.dark`).

**Rule:** components use these semantic classes only (`bg-primary`, `text-muted-foreground`, `bg-score-strong/12`, ...). No hex, rgb or Tailwind palette colours (`bg-blue-500`) in components. A restyle is an edit to `globals.css`.

## Shared components

Generic (`src/components/ui/`):

| Component | Use it for |
|---|---|
| `Button` (`buttonVariants` for links) | every action; one `default` (indigo) button per view. While its action runs, pass `pending` (+ `pendingText`, e.g. "Saving…"): it disables itself, its icon becomes a spinner and it says what it is doing. Never hand-roll `isPending ? … : …` labels |
| `ProgressBar` | how far along: fills with `value`/`max` ("34 of 70"), slides when the end isn't known; `role="progressbar"`, still under reduced motion |
| `WorkInProgress` | background work in one look: what is happening, a `ProgressBar`, an optional count ("3 of 8 scored") and what the person can do meanwhile |
| `Field` | a labelled form control: label above, control, short hint below (`optional` adds "(optional)") |
| `Card`, `CardHeader`, `CardTitle`, `CardDescription`, `CardContent` | every content block |
| `Badge` (`tone`: neutral, accent, strong, medium, weak, danger, outline) | short status labels |
| `PageHeader` | the title block at the top of every page |
| `EmptyState` | any list with nothing in it, with the next action |
| `Skeleton` | loading placeholders shaped like the content |
| `FileDropzone` | every file input: drag and drop + keyboard/click fallback + file chip with remove |
| `SegmentedControl` | 2-4 mutually exclusive options (e.g. PDF / Paste text) |
| `Stat` | a labelled number in a `<dl>` (headline counts) |
| `Input`, `Textarea` | every text field (same border, radius and focus ring) |
| `Select` | a native `<select>` styled like `Input` (best on phones and screen readers) |
| `FilesDropzone` | uploading one or many files at once; `compact` makes it a single row above a list; `single` for one file ("Choose a file"). Say what's accepted in `hint` ("PDF only, up to 10 MB") and check a pick before uploading |
| `DocumentPreview` | a stored PDF shown inline with a PDF / Text switch and "Open original"; text by default below `md` (phones don't render PDFs inline) |
| `Tabs` | page sections (underline tabs with optional counts); the caller renders the panel. Labels never wrap: give a `shortLabel` (shown below `sm`) when a long label would not fit on a phone |
| `HighlightedText` | search snippets: `\u0001…\u0002` markers become `<mark>`, never HTML |
| `BackLink` | the "← Back" link at the top of every inner page: returns to the page it was opened from (links pass `useFromHere(label)` as `state`), else to its `fallback` parent |
| `CheckRow` | a selectable list row: click anywhere to tick; `locked` shows why it can't be ticked ("Already on this job") |

Score display (`src/components/score/`):

| Component | Use it for |
|---|---|
| `ScoreRing` (`size`: `sm` in lists, `lg` on a result) | every score shown anywhere |
| `VerdictBadge` | every verdict tier |
| `RatingIcon` + `ratingLabel()` | a criterion's outcome: green check / amber minus / red cross / grey question, with words ("Meets", "Partly meets", ...) |
| `scoreBand()` | the band behind any score colour (thresholds match the backend verdicts) |
| `useScoreDisplay()` + `fitLabel()` | the header's **Score / Fit** switch. With numbers off, no score, points or "+N points" may appear anywhere: `ScoreRing` (pass `verdict`) shows the fit in words (large) or an icon (small); anything else that prints a score checks `showNumbers` and shows `fitLabel(score, verdict)` instead |

Admin console (`src/features/admin/`), so every tab shows the same thing the same way:
- **`StatusBadge`:** a plan status (trial in indigo with days left "trial · 8d", active, suspended, ended), on the Clients list, the client page and the Today card.
- **`HistoryItem`:** one History line ("Extend trial · who · when · why"); `actionLabel()` turns `client.extend_trial` into "Extend trial".
- **Labels, never codes:** `ROLE_LABEL` (student, institute admin, team, platform admin), `planLabel()` ("Standard"), and `METER_LABEL` from plans ("Match checks", "Re-checks").
- **A reason field is labelled "Why"** (needed for every console change).

Brand (`src/components/brand/`): `Logo` (mark + name) in the header.

Interview prep (`src/features/prep/`): `PrepPackView` (company news, role videos, then one card per key skill) is shared by the job page and, later, the candidate portal. `VideoCard` is a 16:9 thumbnail with a duration chip and "channel · views". `NewsList` is `divide-y` rows of "publisher · date". `CompanySection` is "About {company}": the description, the Wikipedia lead, a `<dl>` of facts in 2–4 columns where every figure ends in a muted "(as of YYYY)", a source line (Wikipedia CC BY-SA · Wikidata), then the key-results news under small uppercase theme headings. The recruiter-only "Not this company? Hide" control appears only when the page passes `onHideProfile`. Every outside link opens in a new tab with `rel="noopener noreferrer nofollow"`, and text from the internet is shown as text only.

Interview practice (`src/features/practice/`):
- **`PracticeList`** (candidate, the job's **Practice** tab):
  - "Practised N of M" with a `ProgressBar`.
  - Three groups that reuse the match page's words: **To work on**, **Strengths**, **Always asked**.
  - Each row: a round tick, the question, the requirement muted, and a chevron. Opening it shows "A good answer shows", "Your resume:" (only when there is evidence) and the private notes `Textarea` with **Save**.
- **`TeamPracticeCard`** (team, the job's Interview prep tab): "Practice questions" with "N questions" collapsed, a "Not shown" badge when switched off, and each question with its requirement or "Always asked". When writing failed, the reason and a **Retry** button (the candidate list's Retry pattern).
- **Candidate list and Analytics → job:** the prep line adds "Practised N of M" (counts only, never the notes).
- **Tabs in the URL:** both job pages keep the open tab in `?tab=` (replace, not push), so a refresh or a shared link opens the same tab.

## Words (one name per action)

Use these exact labels; don't add a second name for the same thing.

| Action / thing | Label |
|---|---|
| Put an opening on the candidates' list (and in Jobs) | **Publish** |
| Take a job off it (team only, job page) | **Archive** |
| Go to a job / candidate | **Open job** · **Open** (in a list row) |
| Return to the list | **All jobs** (or the `BackLink` label) |
| Search the resume database for a job | **Find in database** (once per page) |
| Company's site | **Careers page** · **Apply page** (added by hand) |
| Candidate applies | **Apply** (opens the company's site) |
| Candidate scores themselves | **Check my match** |
| Recruiter hides an item / brings it back | **Hide** · **Show again** |
| Nothing published | **Nothing published yet** |
| Candidate rehearses a question | **Practised** (a tick) · **Practice** (the tab) |

Page titles match the nav: **Jobs**, **Openings**, **Search**, **Analytics**; inner pages use the name the back link shows (**Companies**). A count is shown once (in the tab, or one line), never repeated.

## Patterns

- **Recruiter language, not engine language.** Strengths / Concerns (not pros / cons), "Questions for the screening call", "Meets / Partly meets / Does not meet". Engine details (points, weights, run id, engine version) live in the collapsed **Scoring details** section.
- **Counts must agree everywhere.** Items still to verify are counted apart ("3 of 4 met · 1 to verify"); red-flag groups say "N clear", never "met".
- **Status is quiet when healthy.** The API status shows only when the service is unreachable.
- **Long work shows honest progress:** `WorkInProgress` with a real count when one is known (sync: "34 of 70 companies"; scoring: "3 of 8 scored"), a sliding bar when it isn't (reading a job description, scoring one resume, a company's Check now, gathering prep material, uploading). Never a made-up percentage.
- **State changes look the same everywhere:** the button that started it shows `pending`; the result replaces the old state on screen (React Query `setQueryData` / invalidate), and a refusal is shown next to the control in `role="alert"` text. Optimistic flips (Publish) are corrected from the server when it answers.
- **Page:** `PageHeader` → content `Card`s, `space-y-6` (`space-y-8` on the score page).
- **Header (every role):** logo, main nav, then Score/Fit and sign out. Below `md`, a nav with more than one link gets its own row with the links spread evenly, so none is hidden (below `sm` the links' padding and gap shrink, so a team account's five links fit at 360 px); the user's name and role badges show from `lg`.
- **Phone layouts:** a responsive grid always starts with `grid-cols-1` (`grid grid-cols-1 gap-6 lg:grid-cols-2`), or one long word widens the whole column off screen. Row actions (Hide / Block, counts next to a name) go on their own line below `sm` so the title keeps the width.
- **Result (scorecard):** summary card (`ScoreRing`, title, `VerdictBadge`, one-line summary, `Stat`s) → Strengths / Concerns → screening questions → requirements grouped by type with `RatingIcon`s → collapsed Scoring details.
- **Lists:** a `Card` with `divide-y` rows; each row is one link with a `ScoreRing size="sm"`, title + muted meta line, a badge, and a chevron.
- **Expandable groups:** a full-width button with `aria-expanded` and a rotating chevron.
- **Loading / empty / error:** `Skeleton`s shaped like the content / `EmptyState` with an action / a one-line `role="alert"` message.
- **Tables:** desktop table inside `overflow-x-auto`, plus a stacked card list for phones (`md:hidden` / `hidden md:block`).
- **Cards grid:** collections people come back to (jobs) are a `md:grid-cols-2 lg:grid-cols-3` grid of link cards: title, a muted meta line, then a divided footer with status and counts.
- **Background work:** an item being processed shows a `Badge tone="accent"` with a spinning `Loader2` ("Reading job description", "Scoring"); the list polls (~2.5 s) only while something is in progress, and stops on its own.
- **Bulk actions:** checkboxes on rows plus a fixed bottom bar ("N selected", target, primary action); the bar becomes the confirmation with a link to the result.
- **Navigation:** every inner page starts with a `BackLink`; a link into such a page passes `state={useFromHere('<label of this page>')}`. Tabs, filters and steppers change the URL with `replace` (no extra history entries), and carry `state: location.state` so the back link survives. After create / delete, `navigate(..., { replace: true })` so browser Back never reopens an empty form or a deleted item. `ScrollRestoration` (in `Layout`) opens new pages at the top and restores the position on Back.
- **Destructive actions** are ghost icon buttons with an `aria-label` and a `window.confirm` naming what goes and what stays.
- **Query keys** shared between features live in `src/lib/api/query-keys.ts`; dates go through `formatDateTime()` in `src/lib/format.ts`.

Job openings (`src/features/openings/parts.tsx`): `PublishButton` (the one action on an opening: a primary "Publish", or once published a quiet "✓ Published" plus an "Open job" link, not a toggle; **Archive** (team only) is on the job page; a refusal shows under it), `OpeningBadges` (Closed in danger, "Added by team" accent, role family, level outline, "MBA / PGDM" accent), `OpeningDates` (the one dates line: "Posted today · Apply by 3 Dec (6 days left) · Full time"), `OpeningRow` (a list row: title link, "company · place · posted N days ago · N days left", badges, careers-page link, Publish), `SyncLine` (when openings were gathered, Refresh, or honest progress while gathering), `BoardPanel` (the candidate page link with Copy / Open and its heading). Posting dates use `formatDaysAgo()`; sync times `formatAgo()`. The public candidate page (`BoardPage`) has the portal's bare header (logo only), filters on the client, and an **Apply** primary button per opening that opens the company's careers page in a new tab.

`OpeningForm` (add or edit an opening by hand) uses the same `Field`s as `CompanyForm`. Why an opening is closed is worded once in `closedText()` (`opening-fields.ts`): a team version ("Gone from the company’s careers site") and a candidate version ("No longer open").

Openings companies (`src/features/openings/CompanyForm.tsx`, `src/pages/Companies*.tsx`): `CompanyForm` (careers-address **Fill in**, fields shown per source with "where to find it" hints, **Test** with `TestOutcome`, then Save) is shared by Add and Edit. Admin-only actions are hidden when the API says `can_edit: false`, and the page shows "View only" with a lock instead; the server still enforces the role. Times use `formatDuration()`. A site's error codes are shown in words through `errorText()`.

Before adding a component, check this list; if something new is reusable, put it in `components/` and add it here.
