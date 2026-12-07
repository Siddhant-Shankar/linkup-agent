import { useState } from 'react'
import type { Tab } from '../App'
import type { RunSummary } from '../types'
import { ChatList } from './ChatList'
import { Icon } from './Icon'
import './Sidebar.css'

interface Props {
  tab: Tab
  title: string
  runs: RunSummary[]
  listError: string | null
  currentId: string | null
  onTab: (tab: Tab) => void
  onNewChat: () => void
  onOpenChat: (id: string) => void
}

export function Sidebar({ tab, title, runs, listError, currentId, onTab, onNewChat, onOpenChat }: Props) {
  const [open, setOpen] = useState(false) // phones only; the sidebar is always there on wide screens
  const go = (action: () => void) => () => {
    setOpen(false)
    action()
  }

  return (
    <header className="sidebar" data-open={open} onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}>
      <div className="sidebar-top">
        <img src="/mark.svg" alt="" width="24" height="24" />
        <p className="sidebar-name">
          <strong>Research Agent</strong>
          <span>built on Linkup</span>
        </p>
        <p className="sidebar-title">{title}</p>
        <button type="button" className="sidebar-menu" aria-expanded={open} aria-controls="nav" onClick={() => setOpen(!open)}>
          {open ? 'Close' : 'Menu'}
        </button>
      </div>
      <nav id="nav" className="sidebar-nav" aria-label="Main">
        <button type="button" className="sidebar-item" aria-current={tab === 'chat' && !currentId ? 'page' : undefined} onClick={go(onNewChat)}>
          <Icon name="plus" />
          New chat
        </button>
        <button type="button" className="sidebar-item" aria-current={tab === 'bench' ? 'page' : undefined} onClick={go(() => onTab('bench'))}>
          <Icon name="bars" />
          Benchmark
        </button>
        <ChatList runs={runs} error={listError} currentId={currentId} onOpen={(id) => go(() => onOpenChat(id))()} />
        <button type="button" className="sidebar-item sidebar-settings" aria-current={tab === 'settings' ? 'page' : undefined} onClick={go(() => onTab('settings'))}>
          <Icon name="sliders" />
          Settings
        </button>
      </nav>
    </header>
  )
}
