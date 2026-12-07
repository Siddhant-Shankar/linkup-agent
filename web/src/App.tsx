import { useCallback, useEffect, useState } from 'react'
import './App.css'
import { listRuns, loadKey, saveKey } from './api'
import { Benchmark } from './components/Benchmark'
import { Chat } from './components/Chat'
import { Settings } from './components/Settings'
import { Sidebar } from './components/Sidebar'
import type { RunSummary } from './types'
import { useRun } from './useRun'

export type Tab = 'chat' | 'bench' | 'settings'
const TITLES: Record<Tab, string> = { chat: 'Research Agent', bench: 'Benchmark', settings: 'Settings' }

export function App() {
  const [tab, setTab] = useState<Tab>('chat')
  const [hasKey, setHasKey] = useState(() => loadKey() !== '')
  const [runs, setRuns] = useState<RunSummary[]>([])
  const [listError, setListError] = useState<string | null>(null)

  const refresh = useCallback(() => {
    if (!loadKey()) return
    listRuns().then(
      (r) => {
        setRuns(r.runs)
        setListError(null)
      },
      (e: Error) => setListError(e.message),
    )
  }, [])
  useEffect(refresh, [refresh])

  const { run, pending, error, send, open, clear } = useRun(refresh)

  const onKey = (key: string) => {
    saveKey(key)
    setHasKey(key !== '')
    setRuns([])
    setListError(null)
    if (error?.code === 'bad_key') clear()
    refresh()
  }

  return (
    <div className="app">
      <a className="app-skip" href="#main">Skip to content</a>
      <Sidebar
        tab={tab}
        title={TITLES[tab]}
        runs={runs}
        listError={listError}
        currentId={tab === 'chat' ? (run?.id ?? null) : null}
        onTab={setTab}
        onNewChat={() => {
          clear()
          setTab('chat')
        }}
        onOpenChat={(id) => {
          setTab('chat')
          open(id)
        }}
      />
      <main id="main" className="app-main" tabIndex={-1}>
        {tab === 'chat' ? (
          <Chat run={run} pending={pending} error={error} hasKey={hasKey} onSend={send} onKey={onKey} />
        ) : tab === 'bench' ? (
          <Benchmark />
        ) : (
          <Settings hasKey={hasKey} onKey={onKey} />
        )}
      </main>
    </div>
  )
}
