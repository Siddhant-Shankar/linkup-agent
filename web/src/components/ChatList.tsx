import type { RunSummary } from '../types'
import './ChatList.css'

interface Props {
  runs: RunSummary[]
  error: string | null
  currentId: string | null
  onOpen: (id: string) => void
}

export function ChatList({ runs, error, currentId, onOpen }: Props) {
  return (
    <section className="chat-list" aria-labelledby="past-chats">
      <h2 id="past-chats">Past chats</h2>
      {error ? (
        <p>{error}</p>
      ) : runs.length === 0 ? (
        <p>Questions you send appear here.</p>
      ) : (
        <ul>
          {runs.map((r) => (
            <li key={r.id}>
              <button type="button" title={r.query} aria-current={r.id === currentId ? 'page' : undefined} onClick={() => onOpen(r.id)}>
                <span className="chat-list-query">{r.query}</span>
                {r.status === 'completed' ? null : <span className="chat-list-status">{r.status === 'running' ? 'Running' : 'Failed'}</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
