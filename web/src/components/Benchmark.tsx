import { useEffect, useState } from 'react'
import { getBench } from '../api'
import { money3 } from '../format'
import type { Bench, BenchSet } from '../types'
import './Benchmark.css'
import { BenchTable } from './BenchTable'
import { PairBars } from './PairBars'
import { Wins } from './Wins'

const percent = (v: number) => `${Math.round(v * 100)}%`

function SetSection({ set }: { set: BenchSet }) {
  return (
    <section className="bench-set" aria-labelledby={`set-${set.id}`}>
      <h2 id={`set-${set.id}`}>Set {set.id}</h2>
      <p>{set.about}</p>
      <div className="bench-charts">
        <PairBars title="Cost per fully right task" hint="Lower is better" groups={set.groups} value={(g) => g.costPerCorrect} format={money3} />
        <PairBars title="Fields right" hint="Higher is better" groups={set.groups} value={(g) => g.right / g.fields} format={percent} max={1} />
      </div>
      <BenchTable groups={set.groups} caption={`Set ${set.id}, Exa Agent and our agent (${set.agentVersion}), by effort`} />
      <p className="bench-source">Green: we did better. Bold: the better of the two. From {set.source}</p>
    </section>
  )
}

export function Benchmark() {
  const [bench, setBench] = useState<Bench | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    getBench().then(setBench, (e: Error) => setError(e.message))
  }, [])

  // The README opens with its finding; that sentence leads here too.
  const split = bench ? bench.headline.indexOf('. ') + 1 : 0
  const most = bench?.lose[0]?.fields ?? 1

  return (
    <div className="bench">
      <h1>Our agent against Exa Agent</h1>
      {error ? <p role="alert">{error}</p> : null}
      {!bench && !error ? <p>Loading results…</p> : null}
      {bench ? (
        <>
          <p className="bench-finding">{bench.headline.slice(0, split)} Ours costs less wherever both get the same number of tasks right.</p>
          <Wins sets={bench.sets} />
          <div className="bench-why">
            <section aria-labelledby="win">
              <h2 id="win">More on where we win</h2>
              <p>{bench.win.intro}</p>
              <ul className="bench-points">
                {bench.win.points.map((p) => {
                  const at = p.indexOf(':') + 1
                  return <li key={p}><strong>{p.slice(0, at)}</strong>{p.slice(at)}</li>
                })}
              </ul>
            </section>
            <section aria-labelledby="lose">
              <h2 id="lose">Where we lose</h2>
              <p>{bench.headline}</p>
              <h3>Set B fields we lost at low and medium, by cause</h3>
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
          {bench.sets.map((s) => <SetSection key={s.id} set={s} />)}
          <p className="bench-times">{bench.timeNote}</p>
        </>
      ) : null}
    </div>
  )
}
