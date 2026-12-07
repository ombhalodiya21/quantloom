'use client'

import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import { useEffect, useState } from 'react'
import { AlertOctagon, Github, KeyRound, LogOut, RotateCcw, Search } from 'lucide-react'
import { fetchCurrentUser, oauthLogout } from '@/lib/api'
import type { AccountUser, EnvironmentMode } from '@/lib/types'
import { QuantLoomLockupPro } from './brand/QuantLoomLockupPro'
import { NotificationBell } from './NotificationBell'
import { ThemeToggle } from './ui/ThemeToggle'

type WorkspaceSection = 'lab' | 'projects' | 'backtests' | 'pipeline' | 'live' | 'data'

interface TopNavProps {
  activeWorkspaceSection?: WorkspaceSection
  onWorkspaceSectionChange?: (section: WorkspaceSection) => void
  showWorkspaceSections?: boolean
  accountBalance?: string
  environment: EnvironmentMode
  onEnvironmentChange?: (env: EnvironmentMode) => void
  killSwitchEngaged?: boolean
  onKillSwitchToggle?: () => void
  killSwitchBusy?: boolean
  engineOnline?: boolean | null
  wsStatus?: 'connecting' | 'connected' | 'reconnecting'
  onOpenCommandPalette?: () => void
}

const ENVIRONMENTS: { id: EnvironmentMode; label: string; dotClass: string }[] = [
  { id: 'backtest', label: 'Backtest', dotClass: 'bg-[var(--accent-blue)]' },
  { id: 'paper', label: 'Paper', dotClass: 'bg-[var(--accent-cyan)]' },
  { id: 'live', label: 'Live', dotClass: 'bg-[var(--accent-amber)]' },
]

const WORKSPACE_SECTIONS: { id: WorkspaceSection; label: string }[] = [
  { id: 'lab', label: 'Lab' },
  { id: 'projects', label: 'Projects' },
  { id: 'backtests', label: 'Backtests' },
  { id: 'pipeline', label: 'Pipeline' },
  { id: 'live', label: 'Live' },
  { id: 'data', label: 'Data' },
]

export function TopNav({
  activeWorkspaceSection = 'lab',
  onWorkspaceSectionChange,
  showWorkspaceSections = true,
  accountBalance,
  environment,
  onEnvironmentChange,
  killSwitchEngaged = false,
  onKillSwitchToggle,
  killSwitchBusy = false,
  engineOnline = null,
  wsStatus,
  onOpenCommandPalette,
}: TopNavProps) {
  const pathname = usePathname()
  const router = useRouter()
  const [currentUser, setCurrentUser] = useState<AccountUser | null>(null)
  useEffect(() => {
    let active = true
    void fetchCurrentUser()
      .then((user) => {
        if (active) setCurrentUser(user)
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])
  const globalAdmin = Boolean(currentUser?.is_global_admin)
  const initials = (currentUser?.full_name || currentUser?.email || 'QL')
    .split(/\s+/)
    .map((p) => p[0] || '')
    .join('')
    .slice(0, 2)
    .toUpperCase()
  const handleLogout = async () => {
    try {
      await oauthLogout()
    } catch {
      // Ignore network errors when clearing client state
    }
    try {
      window.sessionStorage.removeItem('quantloom_session_jwt_v1')
    } catch {
      // Ignore storage failures
    }
    setCurrentUser(null)
    router.push('/login')
  }
  return (
    <header className="sticky top-0 z-30 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-2.5">
      <div className="flex items-center gap-5">
        <Link href="/" className="focus:outline-none">
          <QuantLoomLockupPro size={28} />
        </Link>

        {showWorkspaceSections && <nav className="hidden items-center gap-0.5 xl:flex" aria-label="Workspace sections">
          {WORKSPACE_SECTIONS.map((section) => {
            const routeMap: Partial<Record<WorkspaceSection, string>> = {
              projects: '/projects',
              backtests: '/backtests',
              pipeline: '/pipeline',
              live: '/live',
              data: '/data',
            }
            const routeHref = routeMap[section.id]
            return routeHref ? (
              <Link key={section.id} href={routeHref} aria-current={pathname.startsWith(routeHref) ? 'page' : undefined} className={`rounded-md px-2 py-1.5 text-[11px] font-medium transition ${pathname.startsWith(routeHref) ? 'bg-[color-mix(in_srgb,var(--accent-blue)_14%,transparent)] text-[var(--accent-blue)]' : 'text-[var(--text-muted)] hover:bg-[var(--bg-elevated)] hover:text-[var(--text-primary)]'}`}>
                {section.label}
              </Link>
            ) : (
              <button key={section.id} type="button" aria-pressed={activeWorkspaceSection === section.id} onClick={() => onWorkspaceSectionChange?.(section.id)} className={`rounded-md px-2 py-1.5 text-[11px] font-medium transition ${activeWorkspaceSection === section.id ? 'bg-[color-mix(in_srgb,var(--accent-blue)_14%,transparent)] text-[var(--accent-blue)]' : 'text-[var(--text-muted)] hover:bg-[var(--bg-elevated)] hover:text-[var(--text-primary)]'}`}>
                {section.label}
              </button>
            )
          })}
        </nav>}

        <nav className="flex items-center gap-1" aria-label="Primary sections">
          <Link
            href="/settings/brokers"
            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition ${
              pathname.startsWith('/settings/brokers')
                ? 'bg-[color-mix(in_srgb,var(--accent-blue)_15%,transparent)] text-[var(--accent-blue)] ring-1 ring-[color-mix(in_srgb,var(--accent-blue)_40%,transparent)]'
                : 'text-[var(--ql-muted)] hover:text-[var(--ql-text)]'
            }`}
          >
            <KeyRound className="h-3.5 w-3.5" />
            <span>Brokers</span>
          </Link>
          {globalAdmin && <Link href="/admin" aria-current={pathname.startsWith('/admin') ? 'page' : undefined} className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-semibold ${pathname.startsWith('/admin') ? 'bg-[color-mix(in_srgb,var(--accent-amber)_16%,transparent)] text-[var(--accent-amber)]' : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'}`}>
            <span>Admin</span><span className="rounded border border-[var(--accent-amber)]/50 px-1 font-mono text-[9px]">GLOBAL ADMIN</span>
          </Link>}
        </nav>
      </div>

      {onOpenCommandPalette && <button type="button" onClick={onOpenCommandPalette} className="hidden min-w-[150px] max-w-[210px] flex-1 items-center justify-center gap-2 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-mono text-[11px] text-[var(--text-muted)] transition hover:border-[var(--accent-blue)] hover:text-[var(--text-primary)] 2xl:inline-flex"><Search className="h-3 w-3" /><span>Command</span><kbd className="rounded border border-[var(--ql-border)] px-1 text-[10px]">Ctrl K</kbd></button>}

      <div className="flex flex-wrap items-center gap-2.5">
        {accountBalance && <span title="Paper account equity" className="hidden items-center gap-2 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono text-[10px] sm:inline-flex"><span className="text-[var(--text-muted)]">SIM EQUITY</span><strong data-financial className="tabular-nums text-[var(--text-primary)]">{accountBalance}</strong></span>}
        <a
          href="https://github.com/ombhalodiya21/quantloom"
          target="_blank"
          rel="noreferrer"
          aria-label="QuantLoom on GitHub (opens in a new tab)"
          className="inline-flex items-center gap-1.5 rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 text-xs text-[var(--ql-muted)] transition hover:border-[var(--accent-blue)] hover:text-[var(--ql-text)]"
        >
          <Github className="h-4 w-4" aria-hidden="true" />
          <span className="hidden lg:inline">GitHub</span>
        </a>
        {/* Environment Switcher */}
        <div
          role="group"
          aria-label="Execution environment"
          className="inline-flex items-center rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] p-0.5"
        >
          {ENVIRONMENTS.map((item) => {
            const active = environment === item.id
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onEnvironmentChange?.(item.id)}
                className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium transition ${
                  active
                    ? 'bg-[var(--ql-surface)] text-[var(--ql-text)] ring-1 ring-[color-mix(in_srgb,var(--accent-blue)_50%,transparent)]'
                    : 'text-[var(--ql-muted)] hover:text-[var(--ql-text)]'
                }`}
              >
                <span className={`h-1.5 w-1.5 rounded-full ${item.dotClass}`} />
                <span>{item.label}</span>
              </button>
            )
          })}
        </div>

        {/* Engine Health & WebSocket Stream Pill */}
        <div
          className="hidden sm:inline-flex items-center gap-1.5 rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1 text-[11px] font-mono"
          title="FastAPI quantloom-core & WS stream status"
        >
          <span
            className={`h-2 w-2 rounded-full ${
              wsStatus === 'connected' || engineOnline === true
                ? 'bg-[var(--accent-cyan)]'
                : wsStatus === 'reconnecting' || engineOnline === false
                  ? 'bg-[var(--accent-amber)] animate-pulse'
                  : 'bg-[var(--ql-muted)] animate-pulse'
            }`}
          />
          <span className="text-[var(--ql-muted)]">
            {wsStatus === 'reconnecting'
              ? 'ws:reconnecting'
              : wsStatus === 'connected'
                ? 'ws:live'
                : engineOnline === true
                  ? 'quantloom-core'
                  : engineOnline === false
                    ? 'offline-sim'
                    : 'connecting'}
          </span>
        </div>

        {/* Emergency Kill Switch */}
        {onKillSwitchToggle && (
          <button
            type="button"
            disabled={killSwitchBusy}
            onClick={onKillSwitchToggle}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition disabled:opacity-60 ${
              killSwitchEngaged
                ? 'border border-[color-mix(in_srgb,var(--accent-cyan)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-cyan)_15%,transparent)] text-[var(--accent-cyan)] hover:bg-[color-mix(in_srgb,var(--accent-cyan)_25%,transparent)]'
                : 'border border-[color-mix(in_srgb,var(--accent-amber)_60%,transparent)] bg-[var(--accent-amber)] text-[var(--bg-canvas)] hover:brightness-110'
            }`}
          >
            {killSwitchEngaged ? (
              <>
                <RotateCcw className="h-3.5 w-3.5" />
                <span>Reset Kill Switch</span>
              </>
            ) : (
              <>
                <AlertOctagon className="h-3.5 w-3.5" />
                <span>Emergency Kill Switch</span>
              </>
            )}
          </button>
        )}

        <NotificationBell />
        <ThemeToggle compact />
        {currentUser ? (
          <div className="inline-flex items-center gap-1.5 rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1 text-xs">
            <span
              title={`${currentUser.full_name} (${currentUser.email})`}
              className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-[var(--accent-blue)] font-mono text-[10px] font-semibold text-white"
            >
              {initials}
            </span>
            <span className="hidden max-w-[110px] truncate text-[11px] font-medium text-[var(--ql-text)] sm:inline">
              {currentUser.full_name}
            </span>
            <button
              type="button"
              onClick={handleLogout}
              title="Log out"
              aria-label="Log out"
              className="inline-flex items-center rounded p-1 text-[var(--ql-muted)] transition hover:text-[var(--accent-amber)]"
            >
              <LogOut className="h-3.5 w-3.5" />
            </button>
          </div>
        ) : (
          <Link
            href="/login"
            className="rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 text-xs font-medium text-[var(--ql-text)] transition hover:border-[var(--accent-blue)]"
          >
            Sign in
          </Link>
        )}
      </div>
    </header>
  )
}
