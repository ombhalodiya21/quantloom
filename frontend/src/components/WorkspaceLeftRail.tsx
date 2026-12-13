'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { useEffect, useState } from 'react'
import {
  Activity,
  BarChart3,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Code2,
  Database,
  FileText,
  FolderOpen,
  MessageSquare,
  PanelLeftOpen,
  X,
} from 'lucide-react'

const RAIL_LINKS: Array<{
  id: string
  label: string
  href: string
  icon: typeof Code2
}> = [
  { id: 'projects', label: 'Projects', href: '/projects', icon: FolderOpen },
  { id: 'lab', label: 'Lab', href: '/lab', icon: Code2 },
  { id: 'backtests', label: 'Backtests', href: '/backtests', icon: BarChart3 },
  { id: 'research', label: 'Research', href: '/research/default', icon: BookOpen },
  { id: 'live', label: 'Live Fleet', href: '/live', icon: Activity },
  { id: 'data', label: 'Data Catalog', href: '/data', icon: Database },
  { id: 'community', label: 'Community', href: '/community/forum', icon: MessageSquare },
  { id: 'docs', label: 'Docs', href: '/docs', icon: FileText },
]

const VENUE_FEEDS: Array<{ label: string; state: 'online' | 'standby' }> = [
  { label: 'Binance WS API', state: 'online' },
  { label: 'Kotak Neo NSE/NFO', state: 'standby' },
  { label: 'Alpaca IEX', state: 'standby' },
  { label: 'Synthetic Replay', state: 'online' },
]

export function WorkspaceLeftRail() {
  const pathname = usePathname()
  const [expanded, setExpanded] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem('quantloom_rail_expanded')
      if (saved === '1' && window.innerWidth >= 1280) {
        setExpanded(true)
      }
    } catch {
      // Ignore storage failures
    }
  }, [])

  const toggleDesktop = () => {
    setExpanded((prev) => {
      const next = !prev
      try {
        window.localStorage.setItem('quantloom_rail_expanded', next ? '1' : '0')
      } catch {
        // Ignore storage failures
      }
      return next
    })
  }

  const railBody = (mobile: boolean) => (
    <div className="flex h-full min-h-0 flex-col justify-between overflow-y-auto overflow-x-hidden">
      <div>
        <div className="flex h-10 items-center justify-between border-b border-[var(--border-subtle)] px-3">
          {(expanded || mobile) && (
            <span className="truncate font-mono text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
              Workspace
            </span>
          )}
          <button
            type="button"
            onClick={mobile ? () => setMobileOpen(false) : toggleDesktop}
            aria-label={
              mobile
                ? 'Close workspace navigation drawer'
                : expanded
                  ? 'Collapse navigation rail'
                  : 'Expand navigation rail'
            }
            className="ml-auto inline-flex h-6 w-6 items-center justify-center rounded border border-[var(--border-subtle)] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
          >
            {mobile ? (
              <X className="h-3.5 w-3.5" />
            ) : expanded ? (
              <ChevronLeft className="h-3.5 w-3.5" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5" />
            )}
          </button>
        </div>

        <nav aria-label="Workspace quick rail" className="space-y-0.5 p-2">
          {RAIL_LINKS.map(({ id, label, href, icon: Icon }) => {
            const active =
              href === '/research/default'
                ? pathname.startsWith('/research')
                : pathname.startsWith(href)
            return (
              <Link
                key={id}
                href={href}
                onClick={() => setMobileOpen(false)}
                title={label}
                className={`flex h-8 items-center gap-2.5 rounded px-2 text-xs font-medium transition ${
                  active
                    ? 'bg-[var(--accent-brand-tint)] text-[var(--accent-brand)]'
                    : 'text-[var(--text-muted)] hover:bg-[var(--bg-elevated)] hover:text-[var(--text-primary)]'
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                {(expanded || mobile) && <span className="truncate">{label}</span>}
              </Link>
            )
          })}
        </nav>
      </div>

      <div className="border-t border-[var(--border-subtle)] p-2">
        {(expanded || mobile) && (
          <p className="mb-1.5 px-1 font-mono text-[9px] uppercase tracking-wider text-[var(--text-muted)]">
            Venue Feeds
          </p>
        )}
        <div className="space-y-1">
          {VENUE_FEEDS.map((venue) => (
            <div
              key={venue.label}
              title={venue.label}
              className="flex h-6 items-center gap-2 rounded px-2 font-mono text-[10px] text-[var(--text-muted)]"
            >
              <span
                className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                  venue.state === 'online'
                    ? 'bg-[var(--accent-emerald)]'
                    : 'bg-[var(--accent-amber)]'
                }`}
              />
              {(expanded || mobile) && <span className="truncate">{venue.label}</span>}
            </div>
          ))}
        </div>
      </div>
    </div>
  )

  return (
    <>
      <aside
        aria-label="Workspace left rail"
        className={`z-30 hidden min-h-0 shrink-0 flex-col border-r border-[var(--border-subtle)] bg-[var(--bg-surface)] transition-[width] duration-150 lg:flex ${
          expanded ? 'w-[220px]' : 'w-14'
        }`}
      >
        {railBody(false)}
      </aside>

      {!mobileOpen && (
        <button
          type="button"
          onClick={() => setMobileOpen(true)}
          aria-label="Open workspace navigation rail"
          className="fixed bottom-9 left-3 z-30 inline-flex h-8 w-8 items-center justify-center rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-primary)] lg:hidden"
        >
          <PanelLeftOpen className="h-4 w-4" />
        </button>
      )}

      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 flex bg-[var(--bg-overlay)] lg:hidden"
          onMouseDown={() => setMobileOpen(false)}
        >
          <aside
            onMouseDown={(e) => e.stopPropagation()}
            className="flex h-full w-[220px] flex-col border-r border-[var(--border-subtle)] bg-[var(--bg-surface)]"
          >
            {railBody(true)}
          </aside>
        </div>
      )}
    </>
  )
}
