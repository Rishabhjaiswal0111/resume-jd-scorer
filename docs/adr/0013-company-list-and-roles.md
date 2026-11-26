# ADR-0013: The openings company list in the app, and admin / recruiter roles

- **Status:** accepted, 2026-11-26. Changes decision 2 of [ADR-0012](0012-job-openings.md): the company list moved from a file to the database.
- **Request:** a section on the recruiter side showing each company, its careers page, when it was last checked, the data it returned and how long it took (per company and in total), with a way to add new companies. It must be maintainable, and candidates must not be able to see or change it.

## Decisions

### 1. The company list lives in the database (`opening_companies`)
- **Editing from the app** needs a stored list. `companies.toml` is now the starting list plus the region definition: when the table is empty, it is filled from the file (`app/repositories/opening_companies.py`).
- **Adding later from the file:** `make openings-import` adds companies the table lacks and never overwrites an edited one.
- **Shape of a row:** name, sector and source are columns. The source-specific identifiers (board / tenant / pod / site / host / keywords / limits) are one JSONB `settings` field, so a new source type needs no migration.
- **Validation:** every row is checked with the same `Company` model as the file. A row that no longer passes is shown as "Settings invalid" and skipped by syncs, never crashing them.
- **Keys:** a company's key never changes (openings and history refer to it). There is no delete; turning a company off keeps its history.

### 2. Roles: `users.role` is `admin` or `recruiter`
- **Candidates have no accounts.** They only reach `/board/{token}`, which returns published openings and nothing else, so this section is closed to them by construction (`/openings/companies*` answers 401 without a session).
- **Recruiters** see the list, careers pages, history and timings, read-only (the API returns `can_edit: false`; the UI shows "View only").
- **Admins** can add, edit, turn off, Test and Check now. Every one of those endpoints depends on `require_admin` and returns 403 `FORBIDDEN` otherwise. The server enforces this; the UI only hides the buttons.
- **Accounts:** new users are recruiters, and resetting a password keeps the role. `make admin email=…` promotes a user and `make users` lists roles. The demo account is an admin, so a demo shows everything.
- **Audit:** `created_by` / `updated_by` record who changed a company, shown as "last changed … by …".

### 3. Adding a company without knowing the internals
- **Fill in:** the admin pastes the careers-page address. `detect` recognises Greenhouse, Lever (and EU), Ashby, SmartRecruiters, Workday, Oracle and amazon.jobs addresses, fills in the identifiers, and says if the company is already listed. Any other site is offered as SuccessFactors to test.
- **Test:** reads the live site with the settings in the form and saves nothing. It shows how many recent India openings came back, the time taken, the request count and five sample titles, or the error in plain words (for example, http_404 means "check the board / site name").
- **Save, then Check now:** Check now reads just that company in the background, recorded as a one-company sync (`opening_syncs.company_key`). It never counts as the page's "last gathered" and has no too-soon limit, but still waits while another sync runs.

### 4. Times are read from what syncs already store
No new timing code was needed. Per company, the page shows the last read from `opening_fetches` (when, OK / failed, found, new, closed, requests, duration, descriptions read and their time) and the usual time (average of the last 5 successful reads). In total, it shows the last 10 syncs from `opening_syncs` (duration, openings, requests, failures, who started them). `make timings` reports the same rows.

## Consequences
- **The file and the table can drift.** After the first import, edits to `companies.toml` don't apply to existing companies. The file is a seed, not the source of truth.
- **One more role check** for new admin-only endpoints: use `Depends(require_admin)`, and add a 403 case to `tests/integration/test_opening_companies_api.py`.
