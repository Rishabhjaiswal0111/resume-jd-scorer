/** "12:05", "1:02:03" */
export function formatDuration(seconds: number): string {
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  const s = String(seconds % 60).padStart(2, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`
}

const compact = new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 })

/** "1.2M views" */
export function formatViews(count: number): string {
  return `${compact.format(count)} ${count === 1 ? 'view' : 'views'}`
}

/** "US$37.9B" for ISO codes; "37.9B Some Dollar" when Wikidata names an unusual currency. */
export function formatMoney(amount: number, currency: string | null | undefined): string {
  if (currency && /^[A-Z]{3}$/.test(currency)) {
    try {
      return new Intl.NumberFormat(undefined, {
        style: 'currency',
        currency,
        notation: 'compact',
        maximumFractionDigits: 1,
      }).format(amount)
    } catch {
      // unknown ISO code: fall through
    }
  }
  return [compact.format(amount), currency].filter(Boolean).join(' ')
}

/** "35K" / "200,364" style headcount. */
export function formatCount(amount: number): string {
  return amount >= 10_000 ? compact.format(amount) : amount.toLocaleString()
}
