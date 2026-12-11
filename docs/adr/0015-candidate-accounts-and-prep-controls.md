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
- `POST /openings/sync` now needs `require_admin`, because it reads every company's site. Recruiters still see everything (the list, sync status, companies) and publish. Opening the page no longer gathers on its own (removed 2026-11-30): only the admin's "Sync latest data" button or `make openings`.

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
- **Update 11 Dec: PDF only, a preview, remove.**
  - **PDF only for now.** The page says so ("PDF only, up to 10 MB") and checks a pick before uploading: one file, a PDF, not empty, at most 10 MB. The API checks again.
  - **Plain messages:** a file the API can't use gets the same code with words a student can act on (`applicant_service.resume_problem`):
    - not a PDF (Word, text, an image): export as PDF;
    - empty;
    - over 10 MB;
    - more than 20 pages;
    - too much text;
    - damaged or cut short;
    - password-protected;
    - a scan or a picture with no text;
    - fonts that don't map to letters.

    The team's uploads keep the engine's wording.
  - **The same file again** keeps one entry, and the page says "already in your resumes".
  - **Preview:** `GET /me/resumes/{id}` (what we read: name, pages, text) and `GET /me/resumes/{id}/file` (the PDF, inline): the PDF on wide screens, the text on phones.
  - **Remove:** `DELETE /me/resumes/{id}` takes a resume out of the library. Jobs already checked with it keep it. The default can't go until another is the default.
  - **A plan that keeps one resume (Free):** the upload says a new one replaces it.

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

## Amendment (2026-11-27, later): publish = add to Jobs; programmes as a list

### 10. Publishing makes the job
- **What:** `PUT /openings/{id}/publish` now does what "Add to Jobs" does and then publishes, returning `{job_id}`. The JD is read and interview prep gathered right away, not when the first candidate checks their match. A manual opening added with `publish` does the same.
- **Why:** candidates arriving at a published job should find its prep ready, and the team should see the job in Jobs straight away.
- **No description:** an opening whose careers-site description is missing or under 200 characters can't be read or scored, so publishing it answers 422 with a plain message. On 2026-11-27 that applied to 5 of 2,347 open openings.
- **Existing data:** `python -m app.cli openings publish-jobs` makes the job for any published opening that lacks one. Run on 2026-11-27, it made 12 jobs and skipped none.

### 11. Programmes are a list the team keeps
- **Model:** a `programs` table (names unique, ignoring case). `users.program_id` replaces the free-text `users.program`. Migration 0020 turned each distinct typed value into a programme (9 from the demo data) and linked its students.
- **Sign-up:** `GET /programs` is public. Picking a programme is required while the list has any, so a new installation with an empty list can still take sign-ups. Candidates can switch their own programme.
- **Managing the list:** any team account can add or rename a programme. A programme can't be removed while students belong to it (409 `PROGRAM_IN_USE`). A rename shows everywhere at once.
- **Analytics:**
  - **Programmes tab:** each programme with its students, applications, average match, good matches and how many opened prep. Opening a programme shows its students.
  - **Per job:** `/analytics/jobs/{id}` shows applicants by programme, most engaged first, with "No programme" last. Picking a programme narrows the applicant list.
  - **Scope:** only students who applied from their account are counted. The team's own uploads stay on the job page.

## Amendment (2026-11-27, latest): Jobs are exactly the published openings

**Problem:** Jobs (24) and Published (8) disagreed. "New job" and "Add to Jobs" made jobs that candidates never see, and unpublishing left the job in Jobs. The "Published" control looked like a status label but unpublished on click.

**Decision:**
- A job is *published* when its opening is on its owner's candidate list (`OpeningShare`). This is derived, not stored, so it can't drift. `GET /jobs` lists published jobs; `GET /jobs?archived=true` lists the rest.
- Publish is the one way in: it makes the job (JD read, prep gathered) and puts it on the candidates' list. `POST /openings/{id}/job` ("Add to Jobs") is removed, and the UI's "New job" goes to Add opening.
- On openings, a published opening shows "Published · Open job", not a toggle. **Archive** is on the job page (the action is called Archive, not Unpublish). It takes the job off the candidates' list and out of Jobs (candidates, scores and prep kept); Publish brings the same job back. Only an archived job can be deleted. Publish and Archive are team only: the openings and jobs APIs are staff routes, so a candidate account gets 403.
- Jobs made before this (including `make demo`'s 7 jobs, which have no opening) are archived, not deleted.

**Not changed:** `POST /jobs` stays in the API (tests and the demo seed use it), and its jobs are archived by definition.
