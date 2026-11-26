/**
 * Score bands shared by every score display. Thresholds match the backend verdict tiers
 * (engine 1.1+: >= 75 Strong fit, >= 50 Possible fit, otherwise Weak fit).
 */
export type ScoreBand = 'strong' | 'medium' | 'weak'

export function scoreBand(score: number): ScoreBand {
  if (score >= 75) return 'strong'
  if (score >= 50) return 'medium'
  return 'weak'
}

/** Text-colour class for a band (tokens only). */
export const BAND_TEXT: Record<ScoreBand, string> = {
  strong: 'text-score-strong',
  medium: 'text-score-medium',
  weak: 'text-score-weak',
}

export const BAND_STROKE: Record<ScoreBand, string> = {
  strong: 'stroke-score-strong',
  medium: 'stroke-score-medium',
  weak: 'stroke-score-weak',
}

const VERDICT_BAND: Record<string, ScoreBand> = {
  'Strong fit': 'strong',
  'Possible fit': 'medium',
  'Weak fit': 'weak',
  'Not eligible': 'weak',
}

const BAND_LABEL: Record<ScoreBand, string> = {
  strong: 'Strong fit',
  medium: 'Possible fit',
  weak: 'Weak fit',
}

/**
 * A score in words, for when numbers are hidden: the backend's verdict when there is one
 * (it alone knows "Not eligible"), else the score's band. Null when there is no score.
 */
export function fitLabel(
  score: string | number | null | undefined,
  verdict?: string | null,
): string | null {
  if (verdict) return verdict
  if (score === null || score === undefined || score === '') return null
  return BAND_LABEL[scoreBand(Number(score))]
}

/** The band behind a score's colour: the verdict's band when known, else the score's. */
export function fitBand(score: string | number | null | undefined, verdict?: string | null) {
  return (verdict && VERDICT_BAND[verdict]) || scoreBand(Number(score ?? 0))
}
