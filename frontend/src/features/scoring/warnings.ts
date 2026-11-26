/**
 * Run warnings arrive as `code: detail` strings (backend app/pipeline/evaluate.py and
 * jd_parse.py). Known codes become a sentence a recruiter can act on; unknown ones are
 * shown as sent so nothing is hidden.
 */
const MESSAGES: Record<string, string> = {
  possible_prompt_injection:
    'This resume contains text addressed to an AI grader (e.g. "ignore previous instructions"). It was ignored when grading, but review the resume yourself.',
  avoid_grade_contradiction:
    'The model graded a red-flag criterion inconsistently (evidence found, but marked as passing). Check that criterion.',
  criteria_not_evaluated:
    'The model skipped some criteria. They were scored as "not shown in the resume": required skills count as not met, deal-breakers and screening items become questions, and red flags count as absent. Re-score to try again.',
  unknown_criterion_keys_dropped: 'The model returned extra criteria; they were ignored.',
  duplicate_criterion_keys: 'The model graded some criteria twice; the first grade was used.',
}

export function describeWarning(warning: string): string {
  const code = warning.split(':', 1)[0]?.trim() ?? ''
  return MESSAGES[code] ?? warning
}
