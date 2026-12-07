import type { Value } from './types'

const usd4 = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: 4 })
const usd3 = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: 3 })
const usd2 = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })
const seconds = new Intl.NumberFormat('en-US', { minimumFractionDigits: 1, maximumFractionDigits: 1 })
const UPPER = /\b(ceo|cfo|cto|hq|ipo|url|siren|id)\b/g

export const money4 = (v: number) => usd4.format(v)
export const money3 = (v: number) => usd3.format(v)
export const money2 = (v: number) => usd2.format(v)
export const secs = (ms: number) => `${seconds.format(ms / 1000)} s`

/** hq_city -> HQ city */
export function label(name: string): string {
  const words = name.replace(/_/g, ' ').replace(UPPER, (w) => w.toUpperCase())
  return words.charAt(0).toUpperCase() + words.slice(1)
}

export function show(v: Value): string {
  if (Array.isArray(v)) return v.map(show).join(', ')
  if (v !== null && typeof v === 'object') return Object.values(v).map(show).join(', ')
  return String(v)
}

/** Links come from web pages, so only http(s) ones are ever rendered. */
export function host(url: string | null | undefined): string | null {
  if (!url) return null
  try {
    const u = new URL(url)
    return u.protocol === 'https:' || u.protocol === 'http:' ? u.hostname.replace(/^www\./, '') : null
  } catch {
    return null
  }
}
