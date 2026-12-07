import { money2, money3, secs } from '../format'
import type { BenchGroup } from '../types'
import './BenchTable.css'

interface Row {
  name: string
  show: (g: BenchGroup) => string
  /** A number where higher is better, for marking the better agent; left out for plain facts. */
  score?: (g: BenchGroup) => number
}

const ROWS: Row[] = [
  { name: 'Tasks', show: (g) => String(g.tasks) },
  { name: 'Fields right', show: (g) => `${g.right} of ${g.fields}`, score: (g) => g.right },
  { name: 'Partly right', show: (g) => String(g.partial), score: (g) => g.partial },
  { name: 'Wrong', show: (g) => String(g.wrong), score: (g) => -g.wrong },
  { name: 'Blank', show: (g) => String(g.blank), score: (g) => -g.blank },
  { name: 'Tasks fully right', show: (g) => `${g.tasksRight} of ${g.tasks}`, score: (g) => g.tasksRight },
  { name: 'Total cost', show: (g) => money2(g.costUsd), score: (g) => -g.costUsd },
  { name: 'Cost per fully right task', show: (g) => (g.costPerCorrect === null ? 'none right' : money3(g.costPerCorrect)), score: (g) => -(g.costPerCorrect ?? Infinity) },
  // No winner marked on times: Exa's include our polling delay, enough to flip Set B at medium.
  { name: 'Median time', show: (g) => secs(g.medianMs) },
  { name: 'p90 time', show: (g) => secs(g.p90Ms) },
]

export function BenchTable({ groups, caption }: { groups: BenchGroup[]; caption: string }) {
  const leads = (g: BenchGroup, score: Row['score']) => {
    const other = groups.find((o) => o.effort === g.effort && o.agent !== g.agent)
    return score && other ? score(g) > score(other) : false
  }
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
          {ROWS.map(({ name, show, score }) => (
            <tr key={name}>
              <th scope="row">{name}</th>
              {groups.map((g) => (
                <td key={g.effort + g.agent} className={g.agent} data-lead={leads(g, score)}>{show(g)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
