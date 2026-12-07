import { useEffect, useState } from 'react'
import { getBench } from '../api'
import { money3 } from '../format'
import type { Bench, BenchSet } from '../types'
import './Benchmark.css'
import { BenchTable } from './BenchTable'
import { PairBars } from './PairBars'

const percent = (v: number) => `${Math.round(v * 100)}%`

function SetSection({ set }: { set: BenchSet }) {
  return (
    <section className="bench-set" aria-labelledby={`set-${set.id}`}>
      <h2 id={`set-${set.id}`}>Set {set.id}</h2>
      <p className="bench-about">{set.about}</p>
      <div className="bench-charts">
        <PairBars title="Cost per fully right task" hint="Lower is better" groups={set.groups} value={(g) => g.costPerCorrect} format={money3} />
        <PairBars title="Fields right" hint="Higher is better" groups={set.groups} value={(g) => g.right / g.fields} format={percent} max={1} />
      </div>
      <BenchTable groups={set.groups} caption={`Set ${set.id}, Exa Agent and our agent (${set.agentVersion}), by effort`} />
      <p className="bench-source">From {set.source}</p>
    </section>
  )
}

export function Benchmark() {
  const [bench, setBench] = useState<Bench | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    getBench().then(setBench, (e: Error) => setError(e.message))
  }, [])

  // The README opens with its finding; the sentence leads and the figures follow.
  const split = bench ? bench.headline.indexOf('. ') + 1 : 0
  const most = bench?.lose[0]?.fields ?? 1

  return (
    <div className="bench">
      <h1>Benchmark against Exa Agent</h1>
      {error ? <p role="alert">{error}</p> : null}
      {!bench && !error ? <p>Loading results…</p> : null}
      {bench ? (
        <>
          <p className="bench-finding">{bench.headline.slice(0, split)}</p>
          <p className="bench-headline">{bench.headline.slice(split)}</p>
          {bench.sets.map((s) => <SetSection key={s.id} set={s} />)}
          <div className="bench-why">
            <section aria-labelledby="win">
              <h2 id="win">Where we win</h2>
              <p>{bench.win.intro}</p>
              <ul className="bench-points">
                {bench.win.points.map((p) => <li key={p}>{p}</li>)}
              </ul>
            </section>
            <section aria-labelledby="lose">
              <h2 id="lose">Where we lose</h2>
              <p>Set B fields we lost at low and medium, by cause.</p>
              <ul className="bench-causes">
                {bench.lose.map((c) => (
                  <li key={c.cause}>
                    <span>{c.cause}</span>
                    <span className="bench-count">{c.fields}</span>
                    <span className="bench-bar" style={{ width: `${(100 * c.fields) / most}%` }} aria-hidden="true" />
                  </li>
                ))}
              </ul>
            </section>
          </div>
        </>
      ) : null}
    </div>
  )
}
