import { useState } from 'react'
import './KeyForm.css'

export function KeyForm({ onKey }: { onKey: (key: string) => void }) {
  const [key, setKey] = useState('')
  return (
    <form
      className="key-form"
      onSubmit={(e) => {
        e.preventDefault()
        if (key.trim()) onKey(key.trim())
      }}
    >
      <label htmlFor="demo-key">Demo key</label>
      <p id="demo-key-help">Runs cost real money, so sending a question needs the key you were given. It’s kept in this browser.</p>
      <div>
        <input id="demo-key" name="demo-key" type="password" autoComplete="off" spellCheck={false} aria-describedby="demo-key-help" value={key} onChange={(e) => setKey(e.target.value)} />
        <button type="submit">Save key</button>
      </div>
    </form>
  )
}
