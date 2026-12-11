# ADR-0020: The ops tab: anyone by email, trials for any email, daily numbers

- **Status:** accepted and built, 2026-12-11.
- **Request:** an ops dashboard to manage new institutes and individual students and their usage, see basic daily numbers, and extend, stop or start a trial for any email.

## Decisions

### 1. A tab in the existing console, not a second app
- **Where:** **Today** is the first tab of `/admin` and opens by default. It is for the platform admin only (the same router dependency). The other tabs (Clients, Numbers, Plans, Switches, History) are unchanged.
- **Why:** the client page already has every action and its History row ([ADR-0018](0018-institutes-plans-and-limits.md)). Ops needed a faster way in (an email, not a list) and a daily view, not new powers.
- **New institutes:** still created from **Clients → New institute**. They appear under **New this week** on the Today tab.

### 2. Look anyone up by email
- **Endpoint:** `POST /api/v1/admin/ops/person {email}` works for any email, with or without an account. The email is trimmed and lower-cased. It is a POST so the email never appears in a URL, the browser history or the server's access log. It changes nothing, except applying a trial end that was already due.
- **What it returns:**
  - the account (role, confirmed email or not, college, institute, joined, last sign-in);
  - the plan row that applies to them;
  - their own counted actions over the last 30 days (`usage_events.user_id`), so a student inside an institute is visible too;
  - this month's model calls and cost, and the jobs they own;
  - the last 10 emails sent to that address, from `outbound_emails` (the answer to "I never got the code");
  - any trial offers;
  - the console changes made to them or to their institute.
- **What a trial action on the email changes** (`target`):
  - `student`: a student on their own plan, so their own subscription.
  - `institute`: a team account (`org_admin` or `recruiter`) of an institute, so the institute's subscription.
  - `offer`: no account yet, so a trial offer (§4).
  - `none`, with a note:
    - a student who joined with an institute code: access comes from the institute, so change the institute's trial instead;
    - the platform admin account;
    - a team account outside any institute.

### 3. Start, extend and stop: the same actions as the client page
- **Endpoint:** `POST /api/v1/admin/ops/trial {email, action: start|extend|end, days?, reason}` calls `admin_service.act`. The rules and the History row are the same wherever the action comes from.
- **New console actions,** also on the client page:
  - **`start_trial`:** a new trial (the plan's length, or `days`) for someone on Free, whose trial ended, or an institute that ended.
    - It is refused during a running trial: extend that instead.
    - It is refused on a paid plan: change the plan instead.
    - It is refused while suspended: resume first.
    - An institute keeps its seats.
  - **`end_trial`:** stops a trial now. The trial date is set to now and the usual end runs (`billing.apply_due`): a student moves to Free, an institute to `ended` (read-only, nothing deleted).
- **`extend_trial`** is unchanged: it adds days from the later of now and the current end.
- **Changed text:** the reason recorded when a student's trial ends is now "The trial ended", not "The 7-day trial ended", because trials can now be any length.

### 4. Trial offers for emails with no account
- **Table:** `trial_offers` (migration 0026) holds `email`, `days` (1–90), `reason`, `created_by`, `expires_at` (30 days), `used_at`, `used_by` and `cancelled_at`.
- **One open offer per email,** enforced by a partial unique index (`used_at IS NULL AND cancelled_at IS NULL`).
- **When it's used:** when that email signs up on its own (not with an institute code) and the email is confirmed. `verify_service.on_verified` locks the open, unexpired offer and starts the student trial with the offer's days instead of 7, then marks the offer used.
- **Pause switch:** the offer applies even while **Pause trials** is on, because ops chose it for this person.
- **Changes:** **Extend** adds days (at most 90). **Stop** cancels the offer. Each is written to History as `trial_offer.start`, `.extend` or `.end`, with the email.
- **Lapsed offers:** an offer that is stopped or lapsed is never used, and the person gets the usual 7-day trial.

### 5. Daily numbers, counted in India time
- **Endpoint:** `GET /api/v1/admin/ops/daily?days=14` (1–90) returns one row per day, newest first. A day runs midnight to midnight in `OPS_TIMEZONE` (default `Asia/Kolkata`), so "today" matches the team's day.
- **The counts,** each a grouped query on its own ledger (so each can be rechecked with SQL):

| Column | Counted from |
|---|---|
| Sign-ups / via institute | `users` (students on their own / with a code), by `created_at` |
| Confirmed | `users.email_verified_at` |
| Active | distinct accounts with a sign-in (`user_sessions`) or a counted action (`usage_events`) that day |
| Trials in / out | `subscriptions` on a trial plan, by `started_at` / `ended_at` (out includes trials that became paid) |
| New paying | `subscriptions` started on a plan that isn't a trial or Free, by a holder with no earlier paid plan (Standard → Intensive is not a new paying client) |
| Institutes | `organizations.created_at` |
| Jobs, checks, Open Search, re-checks | `usage_events` (held or charged) by meter |
| Model calls, errors, cost | `llm_calls` (errors: status not `success`; cost in USD) |
| Emails sent / failed | `outbound_emails.status` |

- **Follow-up lists:**
  - trials ending in the next 3 days;
  - clients new in the last 7 days (Free students included);
  - students on their own who signed up 1–14 days ago and haven't confirmed their email.

### 6. The card offers only what applies
- **What it shows depends on the state:** Start (or "Offer a trial") on Free, after a trial ended, or for an email with no account; Extend and Stop during a trial or while an offer is open.
- **When nothing applies,** it shows one line instead: "On a paid plan", "Suspended: resume it first", or why an institute's student can't be given a trial. The server refuses the same cases, so a stale page can't get round it.
- **Stop asks first:** it confirms, saying what happens ("They move to Free. Nothing is deleted.").

## Consequences
- **UI:** the **Today** tab has:
  - an email box with a person card: badges, four numbers, days and reason, Start (or "Offer a trial") / Extend / Stop, and the rest behind **Details**;
  - six tiles for today;
  - a 14-day table, where Errors combines failed model calls and failed emails;
  - the three follow-up lists. Clicking a name in a list looks that person up.
- **Tests:** `tests/integration/test_ops.py` (4) and two UI tests in `app/plans.test.tsx`. They cover:
  - an offer, then sign-up while trials are paused, gives the offer's days, and the offer is marked used;
  - stop, start and extend, and a start refused on a running trial and on a paid plan;
  - a stopped or lapsed offer is not used;
  - an institute admin's email acts on the institute;
  - a student who joined with an institute code is refused, with a note;
  - the platform account and a bad email are refused;
  - an upgrade from one paid plan to another isn't counted as new paying;
  - the lookup is a POST (a GET answers 405);
  - the card shows no trial buttons on a paid plan, and Extend / Stop once an offer is open;
  - today's counts and follow-up lists.
  - The existing console test checks that every `/admin` route, these included, answers 403 to a recruiter.
- **Live check (dev, 11 Dec):** today's eight counts matched direct SQL (sign-ups 4, via institute 3, confirmed 6, institutes 3, trials started 2, paid 3, jobs 6, model calls 8). Checked in the browser at 1280 and 390 px. A trial offer was made to `walkthrough-check@example.com` and stopped, which left two History rows.
- **Review (11 Dec), fixed:**
  - "Paid" counted upgrades between paid plans; it now counts new paying clients only.
  - The lookup was a GET, so the email went into access logs; it is now a POST.
  - Two offers started at the same moment gave a 500; the second now gets the usual 422.
  - The card showed all three buttons whatever the state; it now shows only what applies.
  - Team accounts made from the console or the institute page weren't marked as confirmed, unlike `upsert_user`, so the card said "email not confirmed". `add_staff` now marks them confirmed, and the badge is shown for students only.
- **Cost:** `daily` and the follow-up lists call `list_clients` with Free students included, as the Numbers tab already does. That is one pass over every current subscription. It is fine at today's size; past a few thousand students, make the lists direct queries.
- **Not done:** CSV export, a date range picker, and per-programme breakdowns for institutes. The Numbers tab and `make billing who=…` cover these for now.
