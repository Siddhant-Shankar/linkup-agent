import { useState } from 'react'
import type { ApiError } from '../api'
import { EXAMPLES } from '../examples'
import type { Effort, Example, RunRequest, RunView } from '../types'
import './Chat.css'
import { Composer } from './Composer'
import { KeyForm } from './KeyForm'
import { MessageView } from './MessageView'

interface Props {
  run: RunView | null
  pending: boolean
  error: ApiError | null
  hasKey: boolean
  onSend: (request: RunRequest) => void
  onKey: (key: string) => void
}

export function Chat({ run, pending, error, hasKey, onSend, onKey }: Props) {
  const [query, setQuery] = useState('')
  const [effort, setEffort] = useState<Effort>('low')
  const [example, setExample] = useState<Example | null>(null)

  if (run) {
    return (
      <div className="chat">
        <MessageView key={run.id} run={run} />
        {error ? <p className="chat-error" role="alert">{error.message}</p> : null}
      </div>
    )
  }

  const submit = () => {
    const body: RunRequest = { query: query.trim(), effort }
    if (example) Object.assign(body, { outputSchema: example.outputSchema }, example.input ? { input: example.input } : null)
    onSend(body)
  }
  const needsKey = !hasKey || error?.code === 'bad_key'

  return (
    <div className="chat chat-empty">
      <h1>What do you want to look up?</h1>
      <p className="chat-lead">Each answer shows its source and the sentence it came from.</p>
      <Composer
        query={query}
        effort={effort}
        returns={example?.returns ?? null}
        busy={pending}
        disabled={!hasKey}
        onQuery={setQuery}
        onEffort={setEffort}
        onClearReturns={() => setExample(null)}
        onSubmit={submit}
      />
      {error ? <p className="chat-error" role="alert">{error.message}</p> : null}
      {needsKey ? <KeyForm onKey={onKey} /> : null}
      <section className="chat-examples" aria-labelledby="examples">
        <h2 id="examples">Try an example</h2>
        <ul>
          {EXAMPLES.map((e) => (
            <li key={e.label}>
              <button
                type="button"
                aria-pressed={e === example}
                onClick={() => {
                  setExample(e)
                  setQuery(e.query)
                }}
              >
                {e.label}
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
