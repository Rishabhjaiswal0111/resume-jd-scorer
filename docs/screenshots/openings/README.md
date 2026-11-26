# Job openings: the whole flow, screen by screen

Taken from the running app on 2026-11-26 with live data: 70 companies' careers sites, openings posted in India in the last 7 days, plus one opening added by hand. Desktop is 1280 px wide; phone shots are 390 px. Three people appear:

- **Admin**: the placement team lead (the demo account). Sees everything and changes the company list.
- **Recruiter**: a placement-team member. Adds openings and publishes; the company list is read-only.
- **Candidate**: a student. Has no account and only opens the shared jobs-page link.

## 1. Admin: find, add and publish openings

| # | Screen | What to look at |
|---|---|---|
| 01 | ![](01-admin-openings-list.png) | **Openings**: Add opening and Companies at the top, one line on when sites were read, then search, filters (now with **City**) and the list. Rows show the closing date where the site gives one ("4 days left") |
| 02 | ![](02-admin-openings-filter-mba-analyst-bengaluru.png) | Filtered to **MBA** + **Business Analyst** + **Bengaluru**; every count follows the other filters |
| 03 | ![](03-admin-opening-with-apply-by-date.png) | An opening from a careers site: "Posted … · **Apply by** … (N days left) · Full time", read from the job's own page |
| 04 | ![](04-admin-add-opening-form.png) | **Add an opening** by hand: title, company, sector, location, job type, where candidates apply, last day to apply, description; publish now (on by default) |
| 05 | ![](05-admin-added-opening-published.png) | The added opening: **Added by team**, published, with Edit and Close opening |
| 06 | ![](06-admin-closed-opening-with-reopen.png) | **Closed** says why ("Closed by your team") and what candidates see; **Reopen** is its own step (editing never reopens) |
| 07 | ![](07-admin-edit-added-opening.png) | **Edit** uses the same form |
| 08 | ![](08-admin-published-tab-and-candidate-link.png) | **Published** tab: the candidate page link (copy, open, change its heading) and what is on it |

## 2. Admin: companies and careers pages

| # | Screen | What to look at |
|---|---|---|
| 09 | ![](09-admin-companies-list.png) | **Companies & careers pages**: companies on, last read of all sites and how long it took, openings found, sites failing; per company: careers page, last checked, open now, took |
| 10 | ![](10-admin-company-check-now-in-progress.png) | **Check now** running: the button says "Checking…" and a progress box says what is happening |
| 11 | ![](11-admin-company-detail-citi-after-check.png) | After the check: the new read at the top of **Reads of the careers page** (found / new, time, requests, descriptions) |
| 12 | ![](12-admin-add-company-spots-duplicate.png) | **Add company**: pasting a careers page already in the list says so |

## 3. Recruiter

| # | Screen | What to look at |
|---|---|---|
| 13 | ![](13-recruiter-sees-admins-opening-no-edit.png) | An opening another person added: publish it or add it to Jobs, but no Edit / Close (only who added it, or an admin) |
| 14 | ![](14-recruiter-companies-view-only.png) | Companies: same numbers, "View only: an admin changes this list" |
| 15 | ![](15-recruiter-add-company-blocked.png) | Opening the Add company page directly: "Only an admin can add companies". The server refuses these with 403 too |

## 4. Candidate: the jobs page only

| # | Screen | What to look at |
|---|---|---|
| 16 | ![](16-candidate-jobs-page-apply-by-and-details.png) | Only published openings, each with posted and **apply by** dates; **Details** opens inline, **Apply** goes to the company's page (or the team's link for one added by hand) |
| 17 | ![](17-candidate-team-pages-go-to-sign-in.png) | A candidate opening a team page lands on sign-in |
| 18 | ![](18-candidate-jobs-page-phone.png) | The jobs page on a phone |

## 5. Phone views for the team

| # | Screen |
|---|---|
| 19 | ![](19-team-openings-phone.png) |
| 20 | ![](20-team-added-opening-phone.png) |
| 21 | ![](21-team-companies-phone.png) |
