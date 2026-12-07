import { label, show } from '../format'
import type { Cell } from '../types'
import './FieldCitation.css'
import { Quote } from './Quote'
import { SourceLink } from './SourceLink'

export function FieldCitation({ name, cell }: { name: string; cell: Cell }) {
  const value = cell.value === null ? null : show(cell.value)
  return (
    <section className="field">
      {name === 'answer' ? null : <h2>{label(name)}</h2>}
      {value === null ? (
        <>
          <p className="field-value field-missing">Not found</p>
          {cell.reason ? <p className="field-reason">{cell.reason}</p> : null}
        </>
      ) : (
        <>
          <p className={value.length > 90 ? 'field-value field-long' : 'field-value'}>{value}</p>
          {cell.type === 'estimate' ? <p className="field-reason">Estimate. {cell.reason}</p> : null}
          {cell.quote ? <Quote text={cell.quote} value={value} /> : null}
          <SourceLink url={cell.url} />
        </>
      )}
    </section>
  )
}
