import { Fragment } from 'react'
import type { BenchGroup } from '../types'
import './PairBars.css'

interface Props {
  title: string
  hint: string
  groups: BenchGroup[]
  value: (g: BenchGroup) => number | null
  format: (v: number) => string
  /** The length of a full bar; the largest value when left out. */
  max?: number
}

/** Exa and our agent side by side at each effort, as plain HTML bars. */
export function PairBars({ title, hint, groups, value, format, max }: Props) {
  const top = max ?? Math.max(...groups.map((g) => value(g) ?? 0))
  return (
    <figure className="pairs">
      <figcaption>
        {title} <span>{hint}</span>
      </figcaption>
      <dl>
        {groups.map((g) => {
          const v = value(g)
          return (
            <Fragment key={g.effort + g.agent}>
              <dt className={g.agent}>
                {g.agent === 'exa' ? 'Exa' : 'Ours'} {g.effort}
              </dt>
              <dd className={g.agent}>
                <span className="pairs-track" aria-hidden="true">
                  <span style={{ width: `${(100 * (v ?? 0)) / top}%` }} />
                </span>
                <span className="pairs-value">{v === null ? 'none right' : format(v)}</span>
              </dd>
            </Fragment>
          )
        })}
      </dl>
    </figure>
  )
}
