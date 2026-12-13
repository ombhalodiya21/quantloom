'use client'

import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import { useEffect, useRef, useState } from 'react'
import {
  AlertOctagon,
  ChevronDown,
  Database,
  ExternalLink,
  GitBranch,
  KeyRound,
  LogOut,
  RotateCcw,
  Search,
  Settings,
  Shield,
} from 'lucide-react'
import { fetchCurrentUser, oauthLogout } from '@/lib/api'
import type { AccountUser, EnvironmentMode } from '@/lib/types'
import { QuantLoomLockupPro } from './brand/QuantLoomLockupPro'
import { useCommandPaletteOptional } from './CommandPaletteContext'
import { NotificationBell } from './NotificationBell'
import { ThemeToggle } from './ui/ThemeToggle'

type WorkspaceSection =
  | 'projects'
  | 'lab'
  | 'backtests'
  | 'research'
  | 'live'
  | 'data'
  | 'community'
  | 'docs'
  | 'pipeline'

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

const CORE_SECTIONS: {
  id: WorkspaceSection
  label: string
  href: string
  compactVisible?: boolean
}[] = [
  { id: 'projects', label: 'Projects', href: '/projects', compactVisible: true },
  { id: 'lab', label: 'Lab', href: '/lab', compactVisible: true },
  { id: 'backtests', label: 'Backtests', href: '/backtests', compactVisible: true },
  { id: 'research', label: 'Research', href: '/research/default' },
  { id: 'live', label: 'Live', href: '/live', compactVisible: true },
  { id: 'data', label: 'Data', href: '/data' },
  { id: 'community', label: 'Community', href: '/community/forum' },
  { id: 'docs', label: 'Docs', href: '/docs' },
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
  const globalPalette = useCommandPaletteOptional()
  const openPaletteHandler = onOpenCommandPalette ?? globalPalette?.openPalette
  const [currentUser, setCurrentUser] = useState<AccountUser | null>(null)
  const [menuOpen, setMenuOpen] = useState(false)
  const menuRef = useRef<HTMLDivElement | null>(null)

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

  useEffect(() => {
    if (!menuOpen) return undefined
    const handleClickOutside = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setMenuOpen(false)
      }
    }
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMenuOpen(false)
    }
    document.addEventListener('mousedown', handleClickOutside)
    document.addEventListener('keydown', handleKey)
    return () => {
      document.removeEventListener('mousedown', handleClickOutside)
      document.removeEventListener('keydown', handleKey)
    }
  }, [menuOpen])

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
    setMenuOpen(false)
    setCurrentUser(null)
    router.push('/login')
  }

  const healthDotClass =
    wsStatus === 'connected' || engineOnline === true
      ? 'bg-[var(--accent-emerald)]'
      : wsStatus === 'reconnecting' || engineOnline === false
        ? 'bg-[var(--accent-amber)]'
        : 'bg-[var(--text-muted)]'

  const healthLabel =
    wsStatus === 'reconnecting'
      ? 'WebSocket reconnecting'
      : wsStatus === 'connected'
        ? 'QuantLoom Engine · WS Live'
        : engineOnline === true
          ? 'QuantLoom Engine Online'
          : engineOnline === false
            ? 'Offline Simulator Mode'
            : 'Connecting to Engine'

  const modeBadgeClass =
    environment === 'live'
      ? killSwitchEngaged
        ? 'border-[color-mix(in_srgb,var(--accent-crimson)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-crimson)_12%,transparent)] text-[var(--accent-crimson)]'
        : 'border-[color-mix(in_srgb,var(--accent-emerald)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-emerald)_12%,transparent)] text-[var(--accent-emerald)]'
      : environment === 'paper'
        ? 'border-[color-mix(in_srgb,var(--accent-blue)_45%,transparent)] bg-[color-mix(in_srgb,var(--accent-blue)_12%,transparent)] text-[var(--accent-blue)]'
        : 'border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)]'

  const liveTopEdgeClass =
    environment === 'live'
      ? killSwitchEngaged
        ? 'border-t-2 border-t-[var(--accent-crimson)]'
        : 'border-t-2 border-t-[var(--accent-emerald)]'
      : ''

  return (
    <header
      className={`sticky top-0 z-30 flex h-12 min-w-0 max-w-full shrink-0 items-center justify-between gap-2 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 ${liveTopEdgeClass}`}
    >
      {/* Left: Brand Lockup & Primary Studio Navigation */}
      <div className="flex min-w-0 shrink items-center gap-3">
        <Link href="/" className="shrink-0 focus:outline-none">
          <QuantLoomLockupPro size={24} />
        </Link>
        <span
          data-testid="environment-mode-badge"
          className={`hidden shrink-0 whitespace-nowrap rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider sm:inline-block ${modeBadgeClass}`}
        >
          {environment}
        </span>

        {showWorkspaceSections && (
          <nav className="hidden h-full min-w-0 items-center gap-0.5 md:flex" aria-label="Workspace sections">
            {CORE_SECTIONS.map((section) => {
              const isButton = section.id === 'lab' && Boolean(onWorkspaceSectionChange)
              const active = isButton
                ? activeWorkspaceSection === section.id
                : pathname.startsWith(section.href)
              const itemClass = `relative h-12 shrink-0 whitespace-nowrap items-center px-2 text-xs font-medium transition ${
                section.compactVisible ? 'inline-flex' : 'hidden 2xl:inline-flex'
              } ${
                active
                  ? 'text-[var(--text-primary)] after:absolute after:inset-x-2 after:bottom-0 after:h-[2px] after:bg-[var(--accent-brand)]'
                  : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
              }`

              return isButton ? (
                <button
                  key={section.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => onWorkspaceSectionChange?.(section.id)}
                  className={itemClass}
                >
                  {section.label}
                </button>
              ) : (
                <Link
                  key={section.id}
                  href={section.href}
                  aria-current={active ? 'page' : undefined}
                  className={itemClass}
                >
                  {section.label}
                </Link>
              )
            })}
          </nav>
        )}
      </div>

      {/* Center: Compact Command Palette Trigger */}
      {openPaletteHandler && (
        <button
          type="button"
          onClick={openPaletteHandler}
          aria-label="Open Command Palette (Ctrl K)"
          className="hidden h-7 shrink-0 items-center justify-between whitespace-nowrap rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 font-mono text-[11px] text-[var(--text-muted)] transition hover:border-[var(--accent-brand)] hover:text-[var(--text-primary)] lg:inline-flex lg:w-9 lg:justify-center xl:w-44 xl:justify-between xl:px-2.5"
        >
          <span className="inline-flex items-center gap-1.5">
            <Search className="h-3 w-3 shrink-0" />
            <span className="hidden xl:inline">Search...</span>
          </span>
          <kbd className="hidden rounded border border-[var(--border-subtle)] px-1 text-[10px] xl:inline">
            Ctrl K
          </kbd>
        </button>
      )}

      {/* Right: Environment, Kill Switch, Theme, & Account Overflow */}
      <div className="flex shrink-0 items-center gap-1.5">
        {accountBalance && environment !== 'backtest' && (
          <span
            title="Paper account equity"
            className="hidden items-center gap-1.5 whitespace-nowrap px-1.5 font-mono text-[11px] tabular-nums text-[var(--text-muted)] 2xl:inline-flex"
          >
            <span>Eq</span>
            <strong data-financial className="text-[var(--text-primary)]">
              {accountBalance}
            </strong>
          </span>
        )}

        {/* Environment Switcher */}
        <div
          role="group"
          aria-label="Execution environment"
          className="inline-flex items-center rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-0.5"
        >
          {ENVIRONMENTS.map((item) => {
            const active = environment === item.id
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  if (onEnvironmentChange) {
                    onEnvironmentChange(item.id)
                  } else {
                    router.push(`/lab?env=${encodeURIComponent(item.id)}`)
                  }
                }}
                className={`inline-flex items-center gap-1.5 rounded px-2 py-0.5 text-[11px] font-medium transition ${
                  active
                    ? 'bg-[var(--bg-elevated)] text-[var(--text-primary)]'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                <span className={`h-1.5 w-1.5 rounded-full ${item.dotClass}`} />
                <span>{item.label}</span>
              </button>
            )
          })}
        </div>

        {/* Minimal Engine Health Indicator */}
        <span
          title={healthLabel}
          aria-label={healthLabel}
          className={`hidden h-2 w-2 rounded-full sm:inline-block ${healthDotClass}`}
        />

        {/* Emergency Kill Switch */}
        {onKillSwitchToggle && (
          <button
            type="button"
            disabled={killSwitchBusy}
            onClick={onKillSwitchToggle}
            aria-label={killSwitchEngaged ? 'Reset Kill Switch' : 'Emergency Kill Switch'}
            title={killSwitchEngaged ? 'Reset Kill Switch' : 'Emergency Kill Switch'}
            className={`inline-flex h-7 shrink-0 items-center gap-1.5 whitespace-nowrap rounded px-2 text-[11px] font-semibold transition disabled:opacity-60 ${
              killSwitchEngaged
                ? 'border border-[color-mix(in_srgb,var(--accent-cyan)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-cyan)_14%,transparent)] text-[var(--accent-cyan)]'
                : environment === 'backtest'
                  ? 'border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)] hover:border-[var(--accent-amber)] hover:text-[var(--accent-amber)]'
                  : 'border border-[color-mix(in_srgb,var(--accent-amber)_60%,transparent)] bg-[var(--accent-amber)] text-[var(--bg-canvas)] hover:brightness-110'
            }`}
          >
            {killSwitchEngaged ? (
              <>
                <RotateCcw className="h-3.5 w-3.5 shrink-0" />
                <span className="hidden xl:inline">Reset Halt</span>
                <span className="xl:hidden">Reset</span>
              </>
            ) : (
              <>
                <AlertOctagon className="h-3.5 w-3.5 shrink-0" />
                <span className="hidden xl:inline">Kill Switch</span>
                <span className="xl:hidden">Halt</span>
              </>
            )}
          </button>
        )}

        <NotificationBell />
        <ThemeToggle compact />

        {/* Account & Secondary Navigation Menu */}
        <div ref={menuRef} className="relative">
          {currentUser ? (
            <button
              type="button"
              aria-haspopup="menu"
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen((prev) => !prev)}
              className="inline-flex h-7 items-center gap-1.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-1.5 text-xs transition hover:border-[var(--accent-blue)]"
            >
              <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-[var(--accent-blue)] font-mono text-[10px] font-semibold text-[var(--text-on-accent)]">
                {initials}
              </span>
              <ChevronDown className="h-3 w-3 text-[var(--text-muted)]" />
            </button>
          ) : (
            <Link
              href="/login"
              className="inline-flex h-7 items-center rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 text-xs font-medium text-[var(--text-primary)] transition hover:border-[var(--accent-blue)]"
            >
              Sign in
            </Link>
          )}

          {menuOpen && currentUser && (
            <div
              role="menu"
              className="absolute right-0 top-9 z-40 w-56 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] py-1.5 shadow-lg"
            >
              <div className="border-b border-[var(--border-subtle)] px-3 py-2">
                <p className="truncate text-xs font-semibold text-[var(--text-primary)]">
                  {currentUser.full_name}
                </p>
                <p className="truncate font-mono text-[10px] text-[var(--text-muted)]">
                  {currentUser.email}
                </p>
              </div>
              <div className="border-b border-[var(--border-subtle)] py-1 md:hidden">
                {CORE_SECTIONS.map((sec) => (
                  <Link
                    key={sec.id}
                    href={sec.href}
                    onClick={() => setMenuOpen(false)}
                    className="block px-3 py-1.5 text-xs text-[var(--text-primary)] hover:bg-[var(--bg-elevated)]"
                  >
                    {sec.label}
                  </Link>
                ))}
              </div>
              <Link
                href="/settings/brokers"
                onClick={() => setMenuOpen(false)}
                className="flex items-center gap-2 px-3 py-1.5 text-xs text-[var(--text-primary)] hover:bg-[var(--bg-elevated)]"
              >
                <KeyRound className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                <span>Brokers &amp; Vault</span>
              </Link>
              <Link
                href="/data"
                onClick={() => setMenuOpen(false)}
                className="flex items-center gap-2 px-3 py-1.5 text-xs text-[var(--text-primary)] hover:bg-[var(--bg-elevated)]"
              >
                <Database className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                <span>Data Catalog</span>
              </Link>
              <Link
                href="/pipeline"
                onClick={() => setMenuOpen(false)}
                className="flex items-center gap-2 px-3 py-1.5 text-xs text-[var(--text-primary)] hover:bg-[var(--bg-elevated)]"
              >
                <GitBranch className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                <span>Alpha Pipeline</span>
              </Link>
              <Link
                href="/settings/profile"
                onClick={() => setMenuOpen(false)}
                className="flex items-center gap-2 px-3 py-1.5 text-xs text-[var(--text-primary)] hover:bg-[var(--bg-elevated)]"
              >
                <Settings className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                <span>Settings &amp; Security</span>
              </Link>
              {globalAdmin && (
                <Link
                  href="/admin"
                  onClick={() => setMenuOpen(false)}
                  className="flex items-center justify-between px-3 py-1.5 text-xs font-medium text-[var(--accent-amber)] hover:bg-[var(--bg-elevated)]"
                >
                  <span className="inline-flex items-center gap-2">
                    <Shield className="h-3.5 w-3.5" />
                    <span>Global Admin Console</span>
                  </span>
                </Link>
              )}
              <div className="my-1 border-t border-[var(--border-subtle)]" />
              <a
                href="https://github.com/ombhalodiya21/quantloom"
                target="_blank"
                rel="noreferrer"
                onClick={() => setMenuOpen(false)}
                className="flex items-center justify-between px-3 py-1.5 text-xs text-[var(--text-muted)] hover:bg-[var(--bg-elevated)] hover:text-[var(--text-primary)]"
              >
                <span>GitHub Repository</span>
                <ExternalLink className="h-3 w-3" />
              </a>
              <button
                type="button"
                onClick={handleLogout}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs text-[var(--accent-crimson)] hover:bg-[var(--bg-elevated)]"
              >
                <LogOut className="h-3.5 w-3.5" />
                <span>Sign out</span>
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  )
}
