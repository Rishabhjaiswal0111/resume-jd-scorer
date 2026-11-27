# ADR-0015: Candidate accounts, admin-only gathering, and prep controls

- **Status:** accepted, 2026-11-26. Changes [ADR-0013](0013-company-list-and-roles.md) decision 2 ("candidates have no accounts").
- **Request:** three roles. Admin: view and start the openings search, add companies. Recruiter: see everything an admin sees, publish jobs, shape prep before candidates see it (edit, show only some of it or nothing, remove an item, or block it for the future), and drill into analytics. Candidate: see only jobs, parse their resume against a job, and use the prep section.

## Decisions

### 1. Roles are `admin`, `recruiter` and `candidate`
- **Candidates sign up themselves:** `POST /auth/signup` only ever makes `candidate` accounts. Team accounts still come from `make` (`make admin`).
- **Team-only by construction:** every team router (jobs, candidates, runs, prep, openings, companies) is mounted with the `staff_user` dependency in `app/api/v1/__init__.py`, so a candidate's session gets 403 before any handler runs. A new team endpoint can't leak by forgetting a check.
- **Candidates' own API:** `/me/*` (`candidate_user`); the team gets 403 there. Its response shapes (`app/schemas/me.py`) are separate from the team's, so a new field on the team's models never reaches a candidate.
- **The UI** keeps each kind of account in its own area (`RequireAuth area=…`); the server is what enforces it.

### 2. Starting an openings gathering is admin-only
- `POST /openings/sync` now needs `require_admin`, because it reads every company's site. Recruiters still see everything (the list, sync status, companies) and publish. The automatic gathering when the page is opened is unchanged.

### 3. A candidate's match is an application on the publisher's job
- **What a candidate sees:** the openings published on any team member's board (the shared candidate jobs page, now behind a sign-in).
- **Check my match:** turns the opening into a job owned by whoever published it first (the same job "Add to Jobs" makes), and adds the candidate with source `applied`. It is scored by the normal worker, so the team sees it ranked with the rest.
- **One application per account and job:** checking again with a newer resume re-points that application at the new resume and scores it again.
- **What the candidate sees of the result:** the score, verdict, summary, strengths, gaps, and each requirement as met / partly / missing / unclear. Never reasoning, screening questions, weights, the model or cost.

### 4. Prep: approval, sections, show nothing, hide, block
- **Approval (unchanged):** candidates see nothing until the team approves, when review is on.
- **New per-job switches:** `jobs.prep_shown` (false: candidates see no prep at all) and `jobs.prep_hidden_sections` (company, updates, role, skill). The recruiter's own view always shows everything.
- **Hide (unchanged):** removes an item for one job.
- **Block (new, `prep_blocked_items`):** removes a URL from every job's pack for every account, including future gatherings. It is applied when a pack is read, before de-duplication, so the next result takes its place. Admins and recruiters can see the list and allow an item again.

### 5. Candidate prep reuses the portal and its analytics
- **One code path for both:** `/me/jobs/{id}/prep` serves the application's portal (`engagement_service.application_portal` / `record_for` / `flag_for`), so tracking, reports and the drill-down work exactly as for links.
- **Revoke still works:** an invite row is made for each application (its token is never shown), so the team's Revoke also closes the candidate's in-account access.

## Amendment (2026-11-27): resumes per job, who the candidate is, team analytics

### 6. A resume library with a default
- **Library and default:** `candidate_resumes` holds each account's resumes; `users.resume_document_id` is the default. The first resume becomes the default.
- **A different resume per job:** "Check my match" takes `resume_id` (the default when none is given). Checking a job again with another resume re-points the same application and re-scores it, so there is still one application per account and job, and scores can differ by job.
- **Isolation:** another account's resume id answers 404.

### 7. The team sees who applied
- **Who:** `users.program` (degree / programme, asked at sign-up, editable). An application's candidate row carries the account's name, not a name guessed from the PDF.
- **Where it shows:** the job's candidate list, the candidate page and the engagement rows all show the account's email and programme.

### 8. Team analytics (`/analytics`, staff only)
- **Team-wide:** recruiters see what admins see. Acting on a job stays with its owner, so every row says `mine` or names the owner.
- **Actions first, urgent → attention → info:**
  - approve prep that candidates are waiting for
  - review reported items
  - remind good matches who haven't opened prep
  - retry failed checks
  - prep switched off with applicants
  - accounts without a resume
- **Then the numbers:** combined totals; one row per candidate account (searchable, filter by programme, sorted by best match, prep time or recency); one row per job.
- **One candidate:** `/analytics/candidates/{id}` shows every application, with the score, the resume used, the prep state and their activity. On the viewer's own job it links to the full scorecard.

### 9. Demo candidates
`make demo-candidates` (after `make demo`) creates:
- **People:** 12 synthetic candidate accounts with programmes, from the stress corpus.
- **Jobs:** 3 published entry-level openings at fictional companies.
- **Matches:** 14 applications, scored by the real pipeline.
- **Activity:** once prep is gathered (run it again), it approves prep on two jobs, leaving the third as an action, and adds generated prep activity and one reported video.
