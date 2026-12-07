import { useEffect, useState } from 'react'
import type { TraceEvent } from '../types'
import './LiveProgress.css'
import { describe } from './trace'

const SHOWN = 4

export function LiveProgress({ trace, startedAt }: { trace: TraceEvent[]; startedAt: string }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [])
  const elapsed = Math.max(0, Math.floor((now - Date.parse(startedAt)) / 1000))
  const steps = trace.filter((e) => e.kind === 'tool_call' || e.kind === 'verify').slice(-SHOWN)

  return (
    <div className="progress">
      <p className="progress-now">
        <span className="progress-dot" aria-hidden="true" />
        Researching… <span className="progress-time">{elapsed} s</span>
      </p>
      <ol aria-live="polite">
        {steps.map((e) => {
          const { what, detail } = describe(e)
          return (
            <li key={e.seq}>
              <span>{what}</span> <span className="progress-detail">{detail}</span>
            </li>
          )
        })}
      </ol>
    </div>
  )
}
