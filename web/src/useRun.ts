import { useCallback, useEffect, useReducer, useRef } from 'react'
import { ApiError, getRun, startRun } from './api'
import type { RunRequest, RunView, TraceEvent } from './types'

interface State {
  run: RunView | null
  /** A question was sent, or a past chat opened, and the server hasn't answered yet. */
  pending: boolean
  error: ApiError | null
}

type Action =
  | { type: 'clear' }
  | { type: 'pending' }
  | { type: 'open'; run: RunView }
  | { type: 'step'; id: string; event: TraceEvent }
  | { type: 'done'; run: Omit<RunView, 'trace'> }
  | { type: 'error'; error: ApiError }

const EMPTY: State = { run: null, pending: false, error: null }

function reducer(state: State, action: Action): State {
  switch (action.type) {
    case 'clear':
      return EMPTY
    case 'pending':
      return { ...state, pending: true, error: null }
    case 'open':
      return { run: action.run, pending: false, error: null }
    case 'step': {
      const { run } = state
      if (run?.id !== action.id || action.event.seq < run.trace.length) return state
      return { ...state, run: { ...run, costUsd: action.event.spent_usd, trace: [...run.trace, action.event] } }
    }
    case 'done':
      return state.run?.id === action.run.id ? { ...state, run: { ...state.run, ...action.run } } : state
    case 'error':
      return { ...state, pending: false, error: action.error }
  }
}

const asApiError = (e: unknown) => (e instanceof ApiError ? e : new ApiError('client', 'Something went wrong. Reload the page.'))

/** The chat on screen: start one, open a past one, and follow it over SSE while it runs. */
export function useRun(onChange: () => void) {
  const [state, dispatch] = useReducer(reducer, EMPTY)
  const source = useRef<EventSource | null>(null)
  const request = useRef(0) // a newer click wins over a slower, older response

  const stop = useCallback(() => {
    source.current?.close()
    source.current = null
    return ++request.current
  }, [])

  const follow = useCallback(
    (id: string, url: string) => {
      const es = new EventSource(url)
      source.current = es
      es.addEventListener('step', (e) => dispatch({ type: 'step', id, event: JSON.parse(e.data) }))
      es.addEventListener('done', (e) => {
        es.close()
        dispatch({ type: 'done', run: JSON.parse(e.data) })
        onChange()
      })
      es.onerror = () => {
        if (es.readyState !== EventSource.CLOSED || source.current !== es) return // the browser is reconnecting
        getRun(id).then(
          (run) => source.current === es && dispatch({ type: 'open', run }),
          (e) => source.current === es && dispatch({ type: 'error', error: asApiError(e) }),
        )
      }
    },
    [onChange],
  )

  const send = useCallback(
    async (body: RunRequest) => {
      const mine = stop()
      dispatch({ type: 'pending' })
      try {
        const { id, eventsUrl } = await startRun(body)
        onChange()
        if (mine !== request.current) return
        const run: RunView = {
          id, query: body.query, effort: body.effort, status: 'running', createdAt: new Date().toISOString(), costUsd: 0,
          ms: null, capUsd: null, stopReason: null, answer: null, error: null, eventsUrl, trace: [],
        }
        dispatch({ type: 'open', run })
        follow(id, eventsUrl)
      } catch (e) {
        if (mine === request.current) dispatch({ type: 'error', error: asApiError(e) })
      }
    },
    [follow, onChange, stop],
  )

  const open = useCallback(
    async (id: string) => {
      const mine = stop()
      dispatch({ type: 'pending' })
      try {
        const run = await getRun(id)
        if (mine !== request.current) return
        dispatch({ type: 'open', run })
        if (run.eventsUrl) follow(id, run.eventsUrl)
      } catch (e) {
        if (mine === request.current) dispatch({ type: 'error', error: asApiError(e) })
      }
    },
    [follow, stop],
  )

  const clear = useCallback(() => {
    stop()
    dispatch({ type: 'clear' })
  }, [stop])

  useEffect(() => () => source.current?.close(), [])

  return { ...state, send, open, clear }
}
