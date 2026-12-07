import type { Effort } from '../types'
import './EffortSelect.css'

export function EffortSelect({ value, onChange }: { value: Effort; onChange: (effort: Effort) => void }) {
  return (
    <label className="effort">
      <span>Effort</span>
      <select name="effort" value={value} onChange={(e) => onChange(e.target.value as Effort)}>
        <option value="low">Low</option>
        <option value="medium">Medium</option>
        <option value="high">High</option>
      </select>
    </label>
  )
}
