import { host, money4, secs } from '../format'
import type { TraceEvent } from '../types'
import { describe } from './trace'
import './TraceDrawer.css'

export function TraceDrawer({ trace }: { trace: TraceEvent[] }) {
  return (
    <div className="trace" role="region" aria-label="Trace" tabIndex={0}>
      <table>
        <thead>
          <tr>
            <th scope="col">Step</th>
            <th scope="col" className="trace-num">Tokens</th>
            <th scope="col" className="trace-num">Time</th>
            <th scope="col" className="trace-num">Cost</th>
          </tr>
        </thead>
        <tbody>
          {trace.map((e) => {
            const { what, detail } = describe(e)
            const results = e.tool === 'search' ? (e.urls ?? []).filter((u) => host(u)) : []
            return (
              <tr key={e.seq}>
                <td>
                  <span className="trace-what">{what}</span> <span className="trace-detail">{detail}</span>
                  {results.length ? (
                    <details>
                      <summary>{results.length === 1 ? '1 result' : `${results.length} results`}</summary>
                      <ul>
                        {results.map((u, i) => (
                          <li key={i}><a href={u} target="_blank" rel="noreferrer">{u}</a></li>
                        ))}
                      </ul>
                    </details>
                  ) : null}
                </td>
                <td className="trace-num">{e.input_tokens === undefined ? '' : (e.input_tokens + (e.output_tokens ?? 0)).toLocaleString('en-US')}</td>
                <td className="trace-num">{e.ms === undefined ? '' : secs(e.ms)}</td>
                <td className="trace-num">{e.cost_usd === undefined ? '' : money4(Number(e.cost_usd))}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
