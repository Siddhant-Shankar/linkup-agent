import { KeyForm } from './KeyForm'
import './Settings.css'

export function Settings({ hasKey, onKey }: { hasKey: boolean; onKey: (key: string) => void }) {
  return (
    <div className="settings">
      <h1>Settings</h1>
      <p role="status">{hasKey ? 'A demo key is saved in this browser.' : 'No demo key is saved yet.'}</p>
      {hasKey ? (
        <button type="button" onClick={() => onKey('')}>Remove key</button>
      ) : (
        <KeyForm onKey={onKey} />
      )}
      <h2>Who sees your questions</h2>
      <p>Everyone with the demo key sees the same list of past chats, so don’t send anything private.</p>
      <h2>About</h2>
      <p>A demo of a research agent that searches and reads the web through Linkup’s API. It isn’t a Linkup product.</p>
    </div>
  )
}
