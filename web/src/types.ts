export type Effort = 'low' | 'medium' | 'high'
export type RunStatus = 'running' | 'completed' | 'failed'
export type Value = string | number | boolean | null | Value[] | { [key: string]: Value }

export interface RunRequest {
  query: string
  effort: Effort
  outputSchema?: object
  input?: { data: Record<string, string>[] }
}

export interface Example {
  label: string
  query: string
  /** What comes back, in words, shown while the example is in the text box. */
  returns: string
  outputSchema: object
  input?: RunRequest['input']
}

export interface Cell {
  value: Value
  url: string | null
  quote: string | null
  reason: string | null
  type: 'sourced' | 'estimate' | 'not_found'
  status: string
}

export interface FieldsAnswer {
  kind: 'fields'
  note: string | null
  fields: (Cell & { name: string })[]
}

export interface TableAnswer {
  kind: 'table'
  note: string | null
  keyLabel: string
  columns: string[]
  rows: { keys: string[]; cells: Record<string, Cell> }[]
}

export interface TraceEvent {
  seq: number
  kind: string
  ts: string
  row: number | null
  spent_usd: number
  tool?: 'search' | 'fetch'
  target?: string
  urls?: string[]
  failed?: boolean
  refused?: boolean
  cost_usd?: string
  ms?: number
  model?: string
  purpose?: string
  input_tokens?: number
  output_tokens?: number
  cap_usd?: string
  input_rows?: number
  url?: string
  field?: string
  status?: string
  stage?: string
  cells?: number
  filled?: number
  pushbacks?: string[]
  repair?: string[]
  cap_hit?: string
}

export interface RunSummary {
  id: string
  query: string
  effort: Effort
  status: RunStatus
  createdAt: string
  costUsd: number
}

export interface RunView extends RunSummary {
  ms: number | null
  capUsd: number | null
  stopReason: string | null
  answer: FieldsAnswer | TableAnswer | null
  error: string | null
  eventsUrl: string | null
  trace: TraceEvent[]
}

export interface BenchGroup {
  agent: 'exa' | 'linkup'
  effort: Effort
  tasks: number
  fields: number
  right: number
  partial: number
  wrong: number
  blank: number
  tasksRight: number
  costUsd: number
  costPerCorrect: number | null
  medianMs: number
  p90Ms: number
  unanswerable: { right: number; fields: number }
}

export interface BenchSet {
  id: string
  about: string
  agentVersion: string
  source: string
  groups: BenchGroup[]
}

export interface Bench {
  headline: string
  timeNote: string
  sets: BenchSet[]
  win: { intro: string; points: string[] }
  lose: { cause: string; low: number; medium: number; fields: number }[]
}
