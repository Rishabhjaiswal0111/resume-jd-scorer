# Prompt changelog

| Version | Date | Change | Eval pass-rate |
|---|---|---|---|
| jd_parse.v1 | 2026-11-14 | First version: JD -> rubric (operators, importance, keys, excerpts) | not measured yet |
| jd_parse.v2 | 2026-11-14 | Adds knockout / verify_in_screening / group; must_have limited to essentials of long qualification lists; ignore job-board page text | not measured yet |
| jd_parse.v3 | 2026-11-19 | Non-JD text (resume, cover letter, template) -> empty criteria (RUBRIC_EMPTY instead of a made-up rubric); knock-outs only on must_have / must_avoid | not measured yet |
| jd_parse.v4 | 2026-11-24 | v3 + `company` (as the JD names it, else empty) and `industry` (1-3 words) for interview-prep news; criteria rules unchanged | not measured yet |
| evaluate.v3 | 2026-11-17 | Adds `Today's date: {{today}}` so "Present" in date ranges resolves to a real date (before, the model guessed) | not measured yet |
| evaluate.v2 | 2026-11-14 | Transferable evidence -> partial; ~10% tolerance on years; silent screening items -> not_evidenced | not measured yet |
| evaluate.v1 | 2026-11-14 | First version: per-criterion grading, holistic levels, PII placeholders, untrusted resume block | not measured yet |
