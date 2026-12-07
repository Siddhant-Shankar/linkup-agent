import type { Value } from './types'

const UPPER = /\b(ceo|cfo|cto|hq|ipo|url|siren|id|usd)\b/g

// toFixed rounds like Python's format(), so these match the README; Intl rounds 65.35 the other way.
export const money4 = (v: number) => `$${v.toFixed(4)}`
export const money3 = (v: number) => `$${v.toFixed(3)}`
export const money2 = (v: number) => `$${v.toFixed(2)}`
export const secs = (ms: number) => `${(ms / 1000).toFixed(1)} s`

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
