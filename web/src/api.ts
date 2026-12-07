import type { Bench, RunRequest, RunSummary, RunView } from './types'

const KEY = 'research-agent:demo-key'

// Storage can be blocked inside the Hugging Face frame; the key then lasts until the page is closed.
let memoryKey = ''

export function loadKey(): string {
  try {
    return localStorage.getItem(KEY) ?? memoryKey
  } catch {
    return memoryKey
  }
}

export function saveKey(key: string): void {
  memoryKey = key
  try {
    localStorage.setItem(KEY, key)
  } catch {
    // kept in memory
  }
}

export class ApiError extends Error {
  constructor(
    readonly code: string,
    message: string,
  ) {
    super(message)
  }
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response
  try {
    // A header can't carry other characters; a key typed with one is simply wrong.
    const key = loadKey().replace(/[^\x20-\x7e]/g, '')
    res = await fetch(path, { ...init, headers: { 'X-Demo-Key': key, ...init.headers } })
  } catch {
    throw new ApiError('offline', 'The server can’t be reached. Check your connection and try again.')
  }
  const body = await res.json().catch(() => null)
  if (res.ok && body) return body as T
  if (res.status === 422) throw new ApiError('invalid', 'That question can’t be sent. Keep it under 2,000 characters.')
  throw new ApiError(body?.error?.code ?? 'server', body?.error?.message ?? 'The server had a problem. Try again in a minute.')
}

export const startRun = (request: RunRequest) =>
  call<{ id: string; eventsUrl: string }>('/agent/runs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  })
export const getRun = (id: string) => call<RunView>(`/agent/runs/${id}`)
export const listRuns = () => call<{ runs: RunSummary[]; stored: boolean }>('/runs')
export const getBench = () => call<Bench>('/bench')
