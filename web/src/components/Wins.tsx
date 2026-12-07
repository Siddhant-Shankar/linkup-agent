import { money3 } from '../format'
import type { BenchGroup, BenchSet } from '../types'
import './Wins.css'

interface Pair {
  set: string
  exa: BenchGroup
  ours: BenchGroup
}

const pairsOf = (sets: BenchSet[]): Pair[] =>
  sets.flatMap((s) =>
    s.groups
      .filter((g) => g.agent === 'linkup')
      .flatMap((ours) => {
        const exa = s.groups.find((g) => g.agent === 'exa' && g.effort === ours.effort)
        return exa ? [{ set: s.id, exa, ours }] : []
      }),
  )

const best = (pairs: Pair[], lead: (p: Pair) => number) => pairs.filter((p) => lead(p) > 0).sort((a, b) => lead(b) - lead(a))[0]

/** Two values on one scale. */
function Versus({ exa, ours, format }: { exa: number; ours: number; format: (v: number) => string }) {
  const top = Math.max(exa, ours)
  return (
    <dl className="versus">
      <dt>Ours</dt>
      <dd><span className="versus-ours" style={{ width: `${(100 * ours) / top}%` }} /></dd>
      <dd>{format(ours)}</dd>
      <dt>Exa</dt>
      <dd><span className="versus-exa" style={{ width: `${(100 * exa) / top}%` }} /></dd>
      <dd>{format(exa)}</dd>
    </dl>
  )
}

/** The wins, worked out from the results: cost wherever the two agents tie, then the best lead on two other counts. */
export function Wins({ sets }: { sets: BenchSet[] }) {
  const pairs = pairsOf(sets)
  const ties = pairs
    .filter(({ exa, ours }) => exa.tasksRight === ours.tasksRight && exa.costPerCorrect && ours.costPerCorrect && ours.costPerCorrect < exa.costPerCorrect)
    .sort((a, b) => b.ours.tasks - a.ours.tasks)
  const wrong = best(pairs, (p) => p.exa.wrong - p.ours.wrong)
  const none = best(pairs, (p) => p.ours.unanswerable.right - p.exa.unanswerable.right)

  return (
    <section className="wins" aria-labelledby="wins">
      <h2 id="wins">Where we win: same number of tasks right, about a third of the cost or less</h2>
      <div className="wins-lead">
        {ties.map(({ set, exa, ours }) => (
          <article key={set + ours.effort}>
            <h3>
              <strong>{(exa.costPerCorrect! / ours.costPerCorrect!).toFixed(1)}×</strong> cheaper
            </h3>
            <p className="wins-where">Set {set}, {ours.effort} effort, {ours.tasks} tasks</p>
            <Versus exa={exa.costPerCorrect!} ours={ours.costPerCorrect!} format={money3} />
            <p>
              Cost per fully right task. Both got {ours.tasksRight} of {ours.tasks} right.
              {exa.partial > ours.partial ? ` Exa got part credit on ${exa.partial - ours.partial} more fields.` : ''}
            </p>
          </article>
        ))}
      </div>
      <div className="wins-more">
        {wrong ? (
          <article>
            <h3><strong>{wrong.exa.wrong - wrong.ours.wrong}</strong> fewer wrong answers</h3>
            <p className="wins-where">Set {wrong.set}, {wrong.ours.effort} effort, {wrong.ours.fields} fields</p>
            <Versus exa={wrong.exa.wrong} ours={wrong.ours.wrong} format={String} />
            <p>We left {wrong.ours.blank} fields blank, Exa {wrong.exa.blank}.</p>
          </article>
        ) : null}
        {none ? (
          <article>
            <h3><strong>{none.ours.unanswerable.right} of {none.ours.unanswerable.fields}</strong> unanswerable fields right</h3>
            <p className="wins-where">Set {none.set}, {none.ours.effort} effort, {none.ours.unanswerable.fields} fields</p>
            <Versus exa={none.exa.unanswerable.right} ours={none.ours.unanswerable.right} format={String} />
            <p>Questions with no published answer, or a false premise.</p>
          </article>
        ) : null}
      </div>
    </section>
  )
}
