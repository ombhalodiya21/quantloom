'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { AlertOctagon, Github, KeyRound, Moon, RotateCcw, Search, Sun, Terminal } from 'lucide-react'
import type { EnvironmentMode } from '@/lib/types'
import { QuantLoomLogo } from './QuantLoomLogo'
import { useTheme } from './ThemeProvider'

interface TopNavProps {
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
  { id: 'backtest', label: 'Backtest', dotClass: 'bg-[#2563EB]' },
  { id: 'paper', label: 'Paper', dotClass: 'bg-[#06B6D4]' },
  { id: 'live', label: 'Live', dotClass: 'bg-[#D97706]' },
]

export function TopNav({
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
  const { theme, toggleTheme } = useTheme()

  return (
    <header className="sticky top-0 z-30 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--ql-border)] bg-[var(--ql-surface)] px-4 py-2.5">
      <div className="flex items-center gap-5">
        <Link href="/" className="focus:outline-none">
          <QuantLoomLogo variant="lockup" size={30} />
        </Link>

        <nav className="flex items-center gap-1" aria-label="Primary sections">
          <Link
            href="/"
            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition ${
              pathname === '/'
                ? 'bg-[#2563EB]/15 text-[#2563EB] ring-1 ring-[#2563EB]/40'
                : 'text-[var(--ql-muted)] hover:text-[var(--ql-text)]'
            }`}
          >
            <Terminal className="h-3.5 w-3.5" />
            <span>IDE Workspace</span>
          </Link>
          <Link
            href="/settings/brokers"
            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition ${
              pathname.startsWith('/settings/brokers')
                ? 'bg-[#2563EB]/15 text-[#2563EB] ring-1 ring-[#2563EB]/40'
                : 'text-[var(--ql-muted)] hover:text-[var(--ql-text)]'
            }`}
          >
            <KeyRound className="h-3.5 w-3.5" />
            <span>Brokers (BYOK)</span>
          </Link>
        </nav>
      </div>

      <div className="flex flex-wrap items-center gap-2.5">
        <a
          href="https://github.com/ombhalodiya21/quantloom"
          target="_blank"
          rel="noreferrer"
          aria-label="QuantLoom on GitHub (opens in a new tab)"
          className="inline-flex items-center gap-1.5 rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 text-xs text-[var(--ql-muted)] transition hover:border-[#2563EB] hover:text-[var(--ql-text)]"
        >
          <Github className="h-4 w-4" aria-hidden="true" />
          <span className="hidden lg:inline">GitHub</span>
        </a>
        {onOpenCommandPalette && (
          <button
            type="button"
            onClick={onOpenCommandPalette}
            className="hidden md:inline-flex items-center gap-2 rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1 font-mono text-[11px] text-[var(--ql-muted)] transition hover:border-[#2563EB] hover:text-[var(--ql-text)]"
          >
            <Search className="h-3 w-3" />
            <span>Command</span>
            <kbd className="rounded border border-[var(--ql-border)] px-1 text-[10px]">⌘K</kbd>
          </button>
        )}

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
                    ? 'bg-[var(--ql-surface)] text-[var(--ql-text)] ring-1 ring-[#2563EB]/50'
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
                ? 'bg-[#06B6D4]'
                : wsStatus === 'reconnecting' || engineOnline === false
                  ? 'bg-[#D97706] animate-pulse'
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
                ? 'border border-[#06B6D4]/50 bg-[#06B6D4]/15 text-[#06B6D4] hover:bg-[#06B6D4]/25'
                : 'border border-[#D97706]/60 bg-[#D97706] text-[#0D1117] hover:brightness-110'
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

        {/* Light / Dark Theme Toggle */}
        <button
          type="button"
          onClick={toggleTheme}
          aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
          className="inline-flex items-center justify-center rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] p-1.5 text-[var(--ql-text)] transition hover:border-[#2563EB]"
        >
          {theme === 'dark' ? (
            <Sun className="h-4 w-4 text-[#D97706]" />
          ) : (
            <Moon className="h-4 w-4 text-[#2563EB]" />
          )}
        </button>
      </div>
    </header>
  )
}
