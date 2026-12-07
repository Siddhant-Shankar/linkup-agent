import { useState } from 'react'
import { money3, money4, secs } from '../format'
import type { RunView } from '../types'
import { CitationTable } from './CitationTable'
import { FieldCitation } from './FieldCitation'
import { LiveProgress } from './LiveProgress'
import './MessageView.css'
import { StatCard } from './StatCard'
import { TraceDrawer } from './TraceDrawer'

const STOPPED: Record<string, string> = {
  budget_reached: 'The run stopped at its cost cap, so some answers may be missing.',
  time_limit_reached: 'The run stopped at its time limit, so some answers may be missing.',
  iteration_limit_reached: 'The run used all its turns, so some answers may be missing.',
}

export function MessageView({ run }: { run: RunView }) {
  const [showTrace, setShowTrace] = useState(false)
  const { answer, trace } = run
  const count = (tool: string) => trace.filter((e) => e.tool === tool && !e.refused).length
  const cap = run.capUsd ?? Number(trace[0]?.cap_usd ?? 0)
  const stopped = run.stopReason ? STOPPED[run.stopReason] : undefined

  return (
    <article className="message">
      <h1>{run.query}</h1>
      {run.status === 'running' ? <LiveProgress trace={trace} startedAt={run.createdAt} /> : null}
      {run.error ? <p className="message-error" role="alert">{run.error}</p> : null}
      {run.status === 'completed' && answer ? (
        <div className="message-answer">
          {answer.kind === 'table' ? <CitationTable answer={answer} /> : answer.fields.map((f) => <FieldCitation key={f.name} name={f.name} cell={f} />)}
          {answer.note ? <p className="message-note">{answer.note}</p> : null}
          {stopped ? <p className="message-note">{stopped}</p> : null}
        </div>
      ) : null}
      <dl className="message-stats">
        <StatCard label={run.status === 'running' ? 'Cost so far' : 'Cost'} value={money4(run.costUsd)} note={cap ? `of ${money3(cap)} cap` : undefined} />
        {run.ms === null ? null : <StatCard label="Time" value={secs(run.ms)} />}
        <StatCard label="Searches" value={String(count('search'))} />
        <StatCard label="Pages read" value={String(count('fetch'))} />
        <StatCard label="Effort" value={run.effort.charAt(0).toUpperCase() + run.effort.slice(1)} />
      </dl>
      <button type="button" className="message-toggle" aria-expanded={showTrace} aria-controls="trace" onClick={() => setShowTrace(!showTrace)}>
        {showTrace ? 'Hide trace' : 'Show trace'}
      </button>
      <div id="trace">{showTrace ? <TraceDrawer trace={trace} /> : null}</div>
    </article>
  )
}
