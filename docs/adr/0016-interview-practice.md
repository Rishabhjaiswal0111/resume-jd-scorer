# ADR-0016: Interview practice from the job's requirements, ordered by the candidate's gaps

- **Status:** accepted, 2026-12-01.
- **Request:** "Implement what is useful. Plan it, review why it's needed, and whether it really adds value to the product." This followed the Elevatescape teardown ([research/elevatescape.md](../research/elevatescape.md)).

## Why this feature

### The gap in today's product
- **After the match:** a candidate sees a score, "To work on" and "Strengths", then a prep pack of company facts, news and videos. That pack is the same for every candidate and is only read or watched.
- **Nothing answers the candidate's next question:** "what will they ask me, and how do I cover what my resume doesn't show?"
- **The team only sees attention:** it sees who *opened* prep, not who is getting *ready*.

### Why this is the right thing to build (and the others are not, yet)
| Option | Verdict | Evidence |
|---|---|---|
| **Practice questions per requirement, ordered by the candidate's own gaps** | **Build** | Every published job has a parsed rubric of 7–15 requirements, each with the JD text behind it, and every checked candidate has a met / partly / missing result for each one (DB, 2026-12-01). Nobody else can do this ordering without our scoring. |
| Company quiz from the company profile | Not now | Only 13 company profiles exist, 8 with revenue. It would be 5–6 trivia questions on a few jobs. |
| AI-graded mock interview | Later | It needs one LLM call per answer. This feature stores written answers first, which is the input that grading will need. |
| Aptitude tests, video library, sector browsing | No | Commodity content; it doesn't use what makes us different. |

### Cost and risk
- **Cost:** one LLM call per job description, cached by rubric and shared by every candidate. Zero calls per candidate.
- **Risk: weak or invented questions.** Every question must name a requirement that exists in the rubric (checked in code). The prompt grounds each question in that requirement's JD excerpt. Output is plain text.
- **Risk: the team disagrees with the content.** The team sees the same questions on the job's Prep tab and can switch the section off ("practice"), like the other prep sections.
- **What it is not:** these are likely questions written from the JD, not the employer's real interview questions, and the UI says "Likely questions".

### How we will know it worked
- **Share of candidates who practise:** candidates with a checked match who mark at least one question practised.
- **Questions practised per candidate:** shown to the team per application. Later it can be compared with interview outcomes, when those are recorded.

## Decisions

### 1. One question set per rubric, generated in the background
- **Table:** `practice_sets` holds one row per rubric (JD document + prompt version), with status `queued → generating → ready | failed`, the questions as JSON, the LLM call, and the duration.
- **When:** queued when a job's JD is parsed (next to the prep pack), and by `practice backfill` for jobs already parsed.
- **Who runs it:** the existing Postgres-queue worker, after scoring and prep. Nobody is blocked on it.
- **When it fails** (provider error, or an unanswered prompt in manual mode): the team's card shows the reason and a **Retry** button (`POST /jobs/{id}/practice/retry`), which queues the same set again. Only a failed set can be retried; a ready one is never rewritten by hand.
- **No transaction while the LLM answers** ([ADR-0007](0007-stress-test-fixes.md)).

### 2. What gets a question
- **In:** requirements that are skills, experience, education or "other".
- **Out:** location, notice period, relocation, work authorization and other `verify_in_screening` items, and `must_avoid` / `may_avoid`. These are logistics, not something to rehearse.
- **Count:** the LLM writes exactly one question per eligible requirement, with 2–3 points a good answer covers. Unknown or duplicate keys are dropped. A missing key leaves that requirement without a question.
- **Two fixed questions:** "Tell me about yourself" and "Why {company}?" are added in code to every set, because they are asked in almost every interview and need no LLM.

### 3. Personal order, no per-candidate LLM call
- **Order:** the candidate's own criterion results order the questions.
  - **Prepare** (`missing`, `partly`, `unclear`) comes first, high-importance requirements first. The note says the resume doesn't show it.
  - **Show it** (`met`) comes next. The note says to have one example ready.
  - The two general questions come last.
- **"Your resume" line:** what the resume shows for a requirement is repeated only when the evidence is `evidenced` or `partial_evidence`. Otherwise the evaluator's value is "none" or "not stated", which says nothing. This was found in the browser check, on a "Partial Pass" with no evidence.
- **When it opens:** practice opens after a match is checked, as prep does, and follows the same switches (`prep_shown`, revoke).

### 4. Practising: a tick and private notes
- **Storage:** `practice_answers` holds (application, question key) → practised, notes, updated_at.
- **Notes:** only the candidate sees them. The team sees counts only ("Practised 4 of 11"), never the text, on the job's candidate list and on Analytics → the job. A count never exceeds the set's total (a tick left from an older set isn't counted past it).

### 5. Switches
- **`PRACTICE_ENABLED`** (default true) stops new sets from being queued. Tests keep it off unless they test practice.
- **The team's section switch** ("Practice questions" among the prep sections) hides it from candidates. Ticks and notes are kept while it is off.

### 6. Out of scope for this version
- The public prep link (`/prep/{token}`): it has no account to save answers against.
- Rewriting a ready set by hand (only a failed one can be retried).
- Grading answers.
