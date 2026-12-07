import { money2, money3, secs } from '../format'
import type { BenchGroup } from '../types'
import './BenchTable.css'

const ROWS: [string, (g: BenchGroup) => string][] = [
  ['Tasks', (g) => String(g.tasks)],
  ['Fields right', (g) => `${g.right} of ${g.fields}`],
  ['Partly right', (g) => String(g.partial)],
  ['Wrong', (g) => String(g.wrong)],
  ['Blank', (g) => String(g.blank)],
  ['Tasks fully right', (g) => `${g.tasksRight} of ${g.tasks}`],
  ['Total cost', (g) => money2(g.costUsd)],
  ['Cost per fully right task', (g) => (g.costPerCorrect === null ? 'none right' : money3(g.costPerCorrect))],
  ['Median time', (g) => secs(g.medianMs)],
  ['p90 time', (g) => secs(g.p90Ms)],
]

export function BenchTable({ groups, caption }: { groups: BenchGroup[]; caption: string }) {
  return (
    <div className="bench-table" role="region" aria-label={caption} tabIndex={0}>
      <table>
        <caption className="visually-hidden">{caption}</caption>
        <thead>
          <tr>
            <td />
            {groups.map((g) => (
              <th key={g.effort + g.agent} scope="col" className={g.agent}>
                {g.agent === 'exa' ? 'Exa' : 'Ours'} {g.effort}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {ROWS.map(([name, cell]) => (
            <tr key={name}>
              <th scope="row">{name}</th>
              {groups.map((g) => <td key={g.effort + g.agent} className={g.agent}>{cell(g)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
