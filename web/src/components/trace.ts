import { host, label } from '../format'
import type { TraceEvent } from '../types'

const CHECKS: Record<string, string> = {
  verified: 'the quote is on the page and states the value',
  url_not_seen: 'rejected, the page was never opened',
  quote_not_on_page: 'rejected, the quote isn’t on the page',
  value_not_in_quote: 'rejected, the quote doesn’t state the value',
  not_checked: 'nothing to check',
}

/** One trace event in plain words. */
export function describe(e: TraceEvent): { what: string; detail: string } {
  switch (e.kind) {
    case 'run_start':
      return { what: 'Started', detail: e.model ?? '' }
    case 'tool_call': {
      const what = e.tool === 'fetch' ? 'Read page' : 'Searched'
      const target = e.tool === 'fetch' ? (e.target ?? '').replace(/^https?:\/\/(www\.)?/, '') : `“${e.target ?? ''}”`
      if (e.refused) return { what: `${what}: skipped by the budget`, detail: target }
      return { what: e.failed ? `${what}: failed` : what, detail: target }
    }
    case 'llm_call':
      return { what: 'Model call', detail: [e.model, e.purpose].filter(Boolean).join(', ') }
    case 'reader':
      return { what: 'Pulled quotes', detail: host(e.url) ?? '' }
    case 'trim':
      return { what: 'Shortened page', detail: host(e.url) ?? '' }
    case 'verify': {
      const field = (e.field ?? '').replace(/^.*\]\./, '')
      const row = e.row === null ? '' : `, row ${e.row + 1}`
      return { what: `Checked ${field === 'answer' ? 'the answer' : label(field)}${row}`, detail: CHECKS[e.status ?? ''] ?? e.status ?? '' }
    }
    case 'gate':
      return e.repair
        ? { what: 'Asked for a better source', detail: e.repair.map(label).join(', ') }
        : { what: 'Answer check', detail: e.pushbacks ? 'sent back to look again' : 'passed' }
    case 'table':
      return { what: 'Table', detail: e.cells === undefined ? (e.stage ?? '') : `${e.filled ?? 0} of ${e.cells} cells filled` }
    case 'budget':
      return { what: 'Budget limit', detail: (e.cap_hit ?? '').replace(/_/g, ' ') }
    case 'run_end':
      return { what: 'Finished', detail: '' }
    default:
      return { what: e.kind, detail: '' }
  }
}
