import './StatCard.css'

/** One figure with its label. Use inside a <dl>. */
export function StatCard({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="stat">
      <dt>{label}</dt>
      <dd>
        {value}
        {note ? <span> {note}</span> : null}
      </dd>
    </div>
  )
}
