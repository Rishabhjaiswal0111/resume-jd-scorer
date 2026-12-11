# Ops runbook

How to do the everyday ops jobs from the admin console. Sign in as the platform admin; **Admin → Today** opens first. Every change asks for a reason and lands in **History**. The design is in [ADR-0020](adr/0020-ops-tab.md); the plans and limits behind it are in [ADR-0018](adr/0018-institutes-plans-and-limits.md).

## Every morning (2 minutes)

1. **Today's tiles:** sign-ups, active, jobs added, match checks, model cost, errors. Errors above 0 means failed model calls or emails: open the by-day table and check `make api-calls` or `make emails`.
2. **Trials ending in 3 days:** call or write to them before they lapse.
3. **Email not confirmed:** people who signed up over a day ago and never entered the code. Click one to see whether the code email went out (**Details → Emails sent**).
4. **New this week:** new institutes and students. Check that an institute has its admin account and seats.

Days run midnight to midnight India time (`OPS_TIMEZONE`).

## Give someone a trial

Type the email in the box on **Today**, then **Look up**. Enter the days (1–90) and a reason, then press the button. What happens depends on who the email is:

| The email is… | Start trial does | Extend does | Stop trial does |
|---|---|---|---|
| A student on their own plan | A new trial now (refused during a trial or on a paid plan) | Adds days to the running trial; if their trial ended, a new one of those days | Ends it now: they move to Free |
| An institute's admin or recruiter | A new trial for the **whole institute**, keeping its seats | Adds days to the institute's trial | Ends it now: the institute is read-only |
| Not signed up yet | **Offer a trial**: it starts when they sign up and confirm their email, even if trials are paused. Valid 30 days | Adds days to the offer | Cancels the offer |
| A student who joined with an institute code | Refused: their access comes from the institute. Look up the institute's admin instead | | |

Leave **Days** empty on Start for the plan's normal length (7 days for students, 30 for institutes).

## Common requests

- **"I never got the code":** look them up, then **Details → Emails sent**. *failed* means the email didn't go out (SMTP); *logged* means the console backend (dev): nothing was sent, and the code is shown on the person's own screen as "Dev code".
- **"I hit my limit":** open the client (the link on the person card), then **Grant extra** for that meter, with a reason. Grants end with the current month.
- **A new college wants to try us:** **Clients → New institute** (starts a 30-day trial). Add the cell head's email as its admin, then send them the invite code from the client page.
- **They paid offline:** client page → **Change plan** to Standard or Intensive. Payments aren't built yet, so this is how a paid plan starts.
- **Abuse or a chargeback:** client page → **Suspend**. Reading still works and nothing is deleted. **Resume** undoes it.

## When something looks wrong

- **Every number is a query on a ledger** (`usage_events`, `llm_calls`, `outbound_emails`, `subscriptions`), so it can be rechecked with SQL. ADR-0020 lists the source of each column.
- **One account's limits, explained:** `make billing who=<email>`.
- **Who changed what:** **History** tab. A trial offer shows as `trial_offer.start`, `.extend` or `.end`, with the email in the details.
