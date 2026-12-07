import type { Effort } from '../types'
import './Composer.css'
import { EffortSelect } from './EffortSelect'
import { Icon } from './Icon'

interface Props {
  query: string
  effort: Effort
  /** What an example asks for, in words; null for a typed question. */
  returns: string | null
  busy: boolean
  disabled: boolean
  onQuery: (query: string) => void
  onEffort: (effort: Effort) => void
  onClearReturns: () => void
  onSubmit: () => void
}

export function Composer({ query, effort, returns, busy, disabled, onQuery, onEffort, onClearReturns, onSubmit }: Props) {
  const blocked = busy || disabled || query.trim() === ''
  return (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault()
        if (!blocked) onSubmit()
      }}
    >
      <label className="visually-hidden" htmlFor="question">Your question</label>
      <textarea
        id="question"
        name="question"
        rows={3}
        maxLength={2000}
        autoComplete="off"
        placeholder="Who is the CFO of Shopify?"
        value={query}
        onChange={(e) => onQuery(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault()
            e.currentTarget.form?.requestSubmit()
          }
        }}
      />
      {returns ? (
        <p className="composer-returns">
          <span>Returns {returns}</span>
          <button type="button" aria-label="Ask for one plain answer instead" title="Ask for one plain answer instead" onClick={onClearReturns}>
            <Icon name="close" />
          </button>
        </p>
      ) : null}
      <div className="composer-bar">
        <EffortSelect value={effort} onChange={onEffort} />
        <button type="submit" className="composer-send" disabled={blocked}>
          {busy ? 'Sending…' : 'Send'}
          <Icon name="send" />
        </button>
      </div>
    </form>
  )
}
