'use client'

import { Activity, BookOpen, Code2, FileText, Layers, Search, TrendingUp } from 'lucide-react'

export type DockAction = 'lab' | 'chart' | 'backtests' | 'live' | 'notebook' | 'docs' | 'search'

const ITEMS: { id: DockAction; label: string; icon: typeof Activity }[] = [
  { id: 'lab', label: 'Lab', icon: Code2 },
  { id: 'chart', label: 'Charts', icon: Activity },
  { id: 'backtests', label: 'Backtests', icon: TrendingUp },
  { id: 'live', label: 'Live', icon: Layers },
  { id: 'notebook', label: 'Notebook', icon: FileText },
  { id: 'docs', label: 'Docs', icon: BookOpen },
  { id: 'search', label: 'Search', icon: Search },
]

export function QuickDock({ active, onSelect }: { active?: DockAction; onSelect: (action: DockAction) => void }) {
  return <nav aria-label="Workspace quick dock" className="ql-dock fixed bottom-10 left-1/2 z-30 flex -translate-x-1/2 items-center gap-1 rounded-full p-1.5">{ITEMS.map(({ id, label, icon: Icon }) => <button key={id} type="button" title={label} aria-label={label} aria-current={active === id ? 'page' : undefined} onClick={() => onSelect(id)} className={`flex h-9 w-9 items-center justify-center rounded-full transition ${active === id ? 'bg-[var(--accent-blue)] text-[var(--text-on-accent)]' : 'text-[var(--text-muted)] hover:bg-[var(--bg-elevated)] hover:text-[var(--text-primary)]'}`}><Icon className="h-4 w-4" /></button>)}</nav>
}
