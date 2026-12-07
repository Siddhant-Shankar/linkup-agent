import { label, show } from '../format'
import type { Cell, TableAnswer } from '../types'
import './CitationTable.css'
import { Quote } from './Quote'
import { SourceLink } from './SourceLink'

function CitedCell({ cell }: { cell: Cell | undefined }) {
  if (!cell || cell.value === null) {
    return (
      <>
        <span className="cites-missing">Not found</span>
        {cell?.reason ? (
          <details>
            <summary>Why</summary>
            {cell.reason}
          </details>
        ) : null}
      </>
    )
  }
  const value = show(cell.value)
  return (
    <>
      <span className="cites-value">{value}</span>
      <span className="cites-source">
        <SourceLink url={cell.url} />
        {cell.type === 'estimate' ? ' (estimate)' : null}
      </span>
      {cell.quote ? (
        <details>
          <summary>Quote</summary>
          <Quote text={cell.quote} value={value} />
        </details>
      ) : null}
    </>
  )
}

export function CitationTable({ answer }: { answer: TableAnswer }) {
  return (
    <div className="cites-frame" role="region" aria-label="Answer table" tabIndex={0}>
      <table className="cites">
        <thead>
          <tr>
            <th scope="col">{label(answer.keyLabel)}</th>
            {answer.columns.map((c) => <th key={c} scope="col">{label(c)}</th>)}
          </tr>
        </thead>
        <tbody>
          {answer.rows.map((r, i) => (
            <tr key={i}>
              <th scope="row">{r.keys.join(', ')}</th>
              {answer.columns.map((c) => (
                <td key={c} data-label={label(c)}><CitedCell cell={r.cells[c]} /></td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
