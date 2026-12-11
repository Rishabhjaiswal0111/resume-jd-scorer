# ADR-0018: Institutes, plans, limits and the admin console

- **Status:** accepted and built, 2026-12-11. Decisions D1–D11 in [plan-plans-limits-admin-console.md](../plan-plans-limits-admin-console.md) §14 were accepted as recommended ("looks good, implement it").
- **Request:** an admin dashboard to configure every client, set limits, control actions and view analytics. Plans for students on their own and for institutes, each with a trial, built around how a student actually uses the product.

## Decisions

### 1. Institutes split the data (Phase 1)
- **Model:** an `organizations` table and `users.organization_id`. Programmes and blocked prep links belong to an institute. The openings catalogue, the company list and the prep cache stay shared.
- **Roles:**
  - `admin` is the **platform admin** (us): the `/admin` console, the shared openings list.
  - New `org_admin` is an institute's head: its team, seats and invite code. It sees the per-student cap but can't change it: our ops team sets it from the console (`set_student_cap`, changed 11 Dec; `PUT /institute/student-cap` removed).
  - `recruiter` is institute staff.
- **Where "same institute" is decided:** `app/services/tenancy.py` (`same_org`, `staff_ids`), used by every team-wide or candidate-facing read:
  - analytics: overview, per job, per candidate;
  - the candidates' published jobs;
  - programmes;
  - prep blocks.
- **Students on their own** (no institute) see what the platform's own staff publish. Their own added jobs are owned by them, so no one else sees them.
- **Joining an institute:** a student joins with the institute's invite code at sign-up, which takes a seat. `GET /programs` lists a programme only with the right code, so no institute's list is public.
- **Migration 0024** turns the old single workspace into "Demo Institute": every account, programme and blocked link. Existing accounts count as email-confirmed.

### 2. A plan is data, versioned
- **Plans:** `plans` (code, version, prices, entitlements JSON) is seeded from `app/billing/catalog.py` when first needed. After that the database is the source of truth: the console makes new versions, and a client keeps its version until moved.
- **Subscriptions:** a `subscriptions` row puts one plan version on an institute or a student, with one current row per holder; older rows are history. It also carries overrides (with an optional end date), seats and a per-student cap.
- **The resolver:** `billing.service.entitlements(sub)` = the plan's features and limits, then the unexpired overrides. A platform admin outside any institute has no subscription and no limits.

### 3. Every counted action is a ledger row
- **The ledger:** `usage_events` (meter, ref, state `held → charged | refunded`). `hold()` locks the subscription row, counts held and charged events in the period, adds grants, compares the total with the limit, and writes `held`.
- **Idempotent:** the same `ref` again finds the existing row and counts nothing. A refunded row is held again (retry).
- **Settling:** the worker settles a row `charged` when the score works, and `refunded` when it fails or the JD can't be read. A transaction is never held across a model call (ADR-0007).
- **Meters:**
  - **Students on their own:** `job_added` (JD read + match + prep + practice, the unit students think in); `recheck` (another resume on the same job, at most 3 per job); `open_search`.
  - **Institutes:** `match_check` (a pool of per-student × seats, with an optional per-student cap); `publish`.
- **Limits checked first:** where an action makes things before it can be counted (a new job is read by the model as soon as it exists; publishing makes a job), `ensure_room` refuses first.
- **Abuse limits whatever the plan:** jobs and searches per hour per account.

### 4. Plans, trials and what's cut
- **Catalogue v1** is in `catalog.py`; the plan doc's §6 and §7 give the reasons for each number.
- **Student trial:** 7 days, 5 jobs, everything on, no card. It starts when the email is confirmed, once per account (`verify_service`).
- **Student Free:**
  - 3 jobs and 3 Open Search searches a month;
  - 10 followed companies plus the platform's Open Search feed, each job shown 24 h after we find it (at once if it closes within 2 days);
  - prep without videos (the shared YouTube quota): gathering skips video searches with `jobs.prep_videos=false`;
  - the top 3 gap questions, no notes;
  - the top gap across jobs.
- **Institute trial:** 30 days, 50 seats, 3 staff, 10 checks per student. At the end it becomes `ended`: everything stays readable, and changes answer 402 `PLAN_INACTIVE` (`deps.active_plan_for_writes` on the team and `/me` routers).
- **Due changes:** `apply_due` makes them (trial end, monthly roll) when a plan is read, under a row lock. The worker's `billing.upkeep` makes them every few minutes too, and sends the 80% warning email once per period.

### 5. The admin console
- **API:** `/admin/*`, platform admin only (mounted with `require_platform_admin`).
- **Clients:** filters (kind, status, search, hit a limit, include Free) and one client's detail: meters, people, cost from the existing ledgers, grants, overrides, History.
- **Actions**, each with a required reason: change plan, extend trial (or a new trial for a student already on Free), suspend and resume, grant, override and clear an override, reset this month, seats, add a team account, new invite code.
- **Plans:** new versions, and moving clients to another version.
- **Switches:** pause sign-ups, trials, matching, Open Search or prep.
- **Numbers:**
  - revenue booked (price × joined students, not payments);
  - active users;
  - trials started → paid, by week;
  - usage by meter;
  - Open Search credits by pool;
  - who hit a limit;
  - cost per client;
  - colleges with students on their own (institute leads).
- **The audit trail:** every change writes `admin_actions` (who, what, before, after, why) in the same transaction.

### 6. Email
- `email_service` with a `console` backend (dev and tests) and an `smtp` backend.
- Every email is a row in `outbound_emails`, with any code masked.
- In dev the code is also returned (`dev_code`) so a local sign-up can go on.

### 7. Debugging
- `make billing who=<email | institute | code>`: subscriptions, entitlements, overrides, meters, grants, the latest ledger rows and History.
- `make emails [to=]`: outgoing mail.
- `make institute name=…`: a new institute from the command line.
- Logs: `billing_*`, `admin_action`, `email_*` and `student_search*`, each with its ids.

## Consequences
- **Tests:** 17 integration tests in `tests/integration/test_plans_and_limits.py`, one per use case U1–U20 and per review finding. They include:
  - an isolation walk over every team route from the OpenAPI schema; a new route must be classified or the test fails;
  - two requests for the last unit, and for the last seat;
  - parallel trial ends;
  - refunds.
- **Not built:** the weekly matched-jobs email (§6.4 #6). Resume fixes were built the same day: [ADR-0019](0019-resume-fixes.md).
- **Payments aren't built (Phase 7):** the team switches plans on in the console after an offline payment. The student plan page says so.
- **Open Search for students needs `STUDENT_SEARCH_MONTHLY_CREDITS` set, and a paid JSearch plan:** the 200-credit free tier is the platform feed's.
- **The fit hint is a keyword overlap, never a score.** Its thresholds were calibrated on the dev catalogue (see `student_service.FIT_MANY`).
- **Known limits, accepted for the prototype:**
  - `list_clients` and `analytics` loop per client (fine for hundreds);
  - grants last for the period they're given in;
  - a team retry runs uncounted for an account that's out of allowance (logged as `billing_rehold_skipped`).
