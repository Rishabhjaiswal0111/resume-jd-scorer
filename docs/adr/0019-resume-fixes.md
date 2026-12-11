# ADR-0019: Resume fixes for one job

- **Status:** accepted and built, 2026-12-11.
- **Request:** for each requirement a student's resume misses or only partly shows: what to add, where, and only if it's true (plan §6.4 #2). You chose a separate call, sold through the plan (no separate count, no payment yet).

## Decisions

### 1. A separate model call, made only when asked
- **Not inside scoring.** Scoring runs for every check, for team uploads and institute students; most of those would never read fixes.
- **The scoring prompt stays as it is.** ADR-0001: the model grades, code scores. A used prompt never changes, so adding fixes to it would mean a new `evaluate` version and re-scoring.
- **The prompt is `resume_fixes.v1`.** Its input:
  - the requirements whose stored result is `Fail`, `Partial Pass` or `Unknown`, leaving out logistics (location, authorisation), things to avoid, and screening-only requirements;
  - for each, what the resume shows now;
  - the resume, redacted exactly as for scoring (`pii.redact`).
- **The rules:** never invent experience; anything new is something to do ("Not on your resume yet: …"); each fix says where it goes and what must be true to add it.
- **Checks in code:** unknown or repeated keys are dropped and counted (`dropped`). Text is tidied and trimmed. One repair on a malformed answer, like practice.
- **When nothing is missing,** there is no call: an empty, ready set.

### 2. One set per scoring run
- **Storage:** `resume_fix_sets` holds one row per (`run_id`, `prompt_version`), as queue row, result and timing in one.
- **When it's made:** `POST …/fixes` queues it. The worker writes it (no transaction while the model answers). The page polls `GET …/fixes`.
- **Repeats:** asking again changes nothing. A failed set is queued again. A re-check with another resume is a new scoring run, so it gets new fixes.
- **Tracing:** the call is recorded with purpose and trigger `resume_fix`, the student's id and the job. So it appears in the console's cost per client and in `make api-calls`, and the set keeps `llm_call_id`, its timings and why it failed.

### 3. Sold through the plan, not counted
- **Who gets what:**
  - feature `resume_fixes` on: every fix;
  - a student on their own plan without it (Free): the first fix (key requirements first) and "N more fixes on Standard";
  - an institute's plan without it: not offered (403 `FEATURE_NOT_IN_PLAN`, "Not on your institute's plan").
- **Plan versions:** `catalog.VERSIONS` adds v2 of Trial, Standard and Intensive (students), and of Trial and Intensive (institutes), with the feature on. Free and institute Standard stay v1. New clients get v2; existing clients stay on their version until moved (console → Plans → Move). `ensure_catalog` now seeds by version, and never overwrites a version made in the console.
- **No meter:** the cost is about ₹0.07 a set and it's naturally capped (one per check, at most 3 re-checks a job). A later "fixes for 10 jobs" add-on for Free would be a `resume_fix` meter on the same ledger, once payments exist.

## Consequences
- **UI:** a **Fixes** tab on both job pages (published and added): ask → being written → the list (requirement, how far it's met, the fix, where, only if). Free sees one fix and the lock line.
- **Tests:** `tests/integration/test_resume_fixes.py` (3) and `FixesPanel.test.tsx` (3). They cover:
  - written once, retried after a failure, nothing new when asked again;
  - the prompt has no email (redacted) and every gap key;
  - two bad items dropped;
  - traced to the student;
  - Free shows one fix and the count of the rest; institute Standard refuses; nothing before a match.
- **Live check (dev, 11 Dec):**
  - Demo Institute's Standard plan refused it. A console override turned it on.
  - A real match (Assistant Manager, Unit Supply Chain) sent 12 gaps with the resume redacted ([CANDIDATE], [EMAIL], [PHONE +1], [URL]). The prompt was answered in manual mode, and 12 fixes were shown.
  - The override was then cleared, and fixes are refused again.
