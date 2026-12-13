'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import { useRouter } from 'next/navigation'
import {
  Activity,
  AlertOctagon,
  BarChart3,
  BrainCircuit,
  FolderOpen,
  KeyRound,
  Layers,
  Moon,
  Play,
  Search,
  Sun,
  TrendingUp,
} from 'lucide-react'
import { filterCommandItems } from '@/lib/commandPaletteFilter.mjs'
import type {
  BacktestRunSummary,
  EnvironmentMode,
  LiveDeploymentSummary,
  ManagedProject,
} from '@/lib/types'
import { useTheme } from './ThemeProvider'
import { GLOBAL_WATCHLIST_GROUPS } from './WatchlistSidebar'

interface CommandItem {
  id: string
  category: string
  label: string
  hint: string
  keywords: string
  onSelect: () => void
}

interface CommandPaletteProps {
  open: boolean
  onClose: () => void
  onSelectSymbol: (symbol: string) => void
  onSwitchEnvironment: (env: EnvironmentMode) => void
  onRunBacktest: () => void
  onOpenAiStrategist: () => void
  onToggleKillSwitch: () => void
  killSwitchEngaged: boolean
  projects?: ManagedProject[]
  backtests?: BacktestRunSummary[]
  deployments?: LiveDeploymentSummary[]
}

export function CommandPalette({
  open,
  onClose,
  onSelectSymbol,
  onSwitchEnvironment,
  onRunBacktest,
  onOpenAiStrategist,
  onToggleKillSwitch,
  killSwitchEngaged,
  projects = [],
  backtests = [],
  deployments = [],
}: CommandPaletteProps) {
  const [query, setQuery] = useState('')
  const [activeIndex, setActiveIndex] = useState(0)
  const inputRef = useRef<HTMLInputElement | null>(null)
  const { theme, toggleTheme } = useTheme()
  const router = useRouter()

  useEffect(() => {
    if (!open) return
    setQuery('')
    setActiveIndex(0)
    const id = window.setTimeout(() => {
      inputRef.current?.focus()
    }, 10)
    return () => window.clearTimeout(id)
  }, [open])

  const items = useMemo<CommandItem[]>(() => {
    const actions: CommandItem[] = [
      {
        id: 'act-run-backtest',
        category: 'Action',
        label: 'Run Backtest on Current Strategy',
        hint: 'Backtester',
        keywords: 'run backtest execute tear sheet',
        onSelect: () => {
          onRunBacktest()
          onClose()
        },
      },
      {
        id: 'act-open-ai',
        category: 'Action',
        label: 'Open AI Quant Strategist & WFO Validator',
        hint: 'AI Strategist',
        keywords: 'ai quant strategist generator walk forward wfo',
        onSelect: () => {
          onOpenAiStrategist()
          onClose()
        },
      },
      {
        id: 'nav-projects',
        category: 'Navigation',
        label: 'Projects Dashboard',
        hint: '/projects',
        keywords: 'projects workspace folders tags share',
        onSelect: () => {
          router.push('/projects')
          onClose()
        },
      },
      {
        id: 'nav-lab',
        category: 'Navigation',
        label: 'Strategy IDE & Chart Workstation',
        hint: '/lab',
        keywords: 'lab ide monaco editor chart',
        onSelect: () => {
          router.push('/lab')
          onClose()
        },
      },
      {
        id: 'nav-backtests',
        category: 'Navigation',
        label: 'Backtest History & Tear Sheets',
        hint: '/backtests',
        keywords: 'backtests history compare reports pdf',
        onSelect: () => {
          router.push('/backtests')
          onClose()
        },
      },
      {
        id: 'nav-backtests-compare',
        category: 'Navigation',
        label: 'Compare Backtest Benchmarks',
        hint: '/backtests/compare',
        keywords: 'compare benchmark equity curve dsr',
        onSelect: () => {
          router.push('/backtests/compare')
          onClose()
        },
      },
      {
        id: 'nav-live',
        category: 'Navigation',
        label: 'Live & Paper Deployments Fleet',
        hint: '/live',
        keywords: 'live deployments fleet supervisor prop desk',
        onSelect: () => {
          router.push('/live')
          onClose()
        },
      },
      {
        id: 'nav-pipeline',
        category: 'Navigation',
        label: 'Research Pipeline Kanban',
        hint: '/pipeline',
        keywords: 'pipeline kanban research ideas',
        onSelect: () => {
          router.push('/pipeline')
          onClose()
        },
      },
      {
        id: 'nav-data',
        category: 'Navigation',
        label: 'Data Marketplace & Quality Telemetry',
        hint: '/data',
        keywords: 'data marketplace parquet nfo options',
        onSelect: () => {
          router.push('/data')
          onClose()
        },
      },
      {
        id: 'act-env-backtest',
        category: 'Environment',
        label: 'Switch Environment -> Backtest',
        hint: 'Backtest',
        keywords: 'environment mode backtest',
        onSelect: () => {
          onSwitchEnvironment('backtest')
          onClose()
        },
      },
      {
        id: 'act-env-paper',
        category: 'Environment',
        label: 'Switch Environment -> Paper Trading',
        hint: 'Paper',
        keywords: 'environment mode paper trading ledger',
        onSelect: () => {
          onSwitchEnvironment('paper')
          onClose()
        },
      },
      {
        id: 'act-env-live',
        category: 'Environment',
        label: 'Switch Environment -> Live Execution',
        hint: 'Live',
        keywords: 'environment mode live execution',
        onSelect: () => {
          onSwitchEnvironment('live')
          onClose()
        },
      },
      {
        id: 'act-kill-switch',
        category: 'Risk',
        label: killSwitchEngaged
          ? 'Reset / Re-Arm Emergency Kill Switch'
          : 'Engage Emergency Kill Switch (Halt All)',
        hint: 'Risk Engine',
        keywords: 'kill switch halt emergency flatten stop',
        onSelect: () => {
          onToggleKillSwitch()
          onClose()
        },
      },
      {
        id: 'act-theme',
        category: 'Preferences',
        label:
          theme === 'dark'
            ? 'Switch to Sunlit Brushed-Aluminum Light'
            : 'Switch to Obsidian Dark',
        hint: theme === 'dark' ? 'Light' : 'Dark',
        keywords: 'theme dark light obsidian sunlit brushed aluminum mode colors',
        onSelect: () => {
          toggleTheme()
          onClose()
        },
      },
      {
        id: 'act-brokers',
        category: 'Navigation',
        label: 'Open Broker & BYOK Credential Vault',
        hint: '/settings/brokers',
        keywords: 'settings brokers keys fernet binance kotak alpaca',
        onSelect: () => {
          router.push('/settings/brokers')
          onClose()
        },
      },
      {
        id: 'nav-profile',
        category: 'Navigation',
        label: 'Profile, Passkeys, TOTP 2FA & GDPR',
        hint: '/settings/profile',
        keywords: 'settings profile security 2fa totp passkey webauthn gdpr',
        onSelect: () => {
          router.push('/settings/profile')
          onClose()
        },
      },
      {
        id: 'nav-notifications',
        category: 'Navigation',
        label: 'Alert Channels & Quiet Hours',
        hint: '/settings/notifications',
        keywords: 'notifications telegram email webhook ntfy alerts',
        onSelect: () => {
          router.push('/settings/notifications')
          onClose()
        },
      },
      {
        id: 'act-gh-repo',
        category: 'GitHub',
        label: 'Open QuantLoom Repository on GitHub',
        hint: 'ombhalodiya21/quantloom',
        keywords: 'github source repository docs code',
        onSelect: () => {
          window.open('https://github.com/ombhalodiya21/quantloom', '_blank', 'noopener,noreferrer')
          onClose()
        },
      },
    ]

    const projectItems: CommandItem[] = projects.map((proj) => ({
      id: `proj-${proj.id}`,
      category: 'Project',
      label: `${proj.name}${proj.folder ? ` (${proj.folder})` : ''}`,
      hint: proj.market_preset,
      keywords: `project ${proj.name} ${proj.folder || ''} ${(proj.tags || []).join(' ')}`,
      onSelect: () => {
        router.push(`/lab/${proj.id}`)
        onClose()
      },
    }))

    const backtestItems: CommandItem[] = backtests.map((bt) => ({
      id: `bt-${bt.id}`,
      category: 'Backtest',
      label: `${bt.name || bt.symbol} · ${bt.timeframe} (${bt.id.slice(0, 8)})`,
      hint: `Sharpe ${Number(bt.sharpe ?? 0).toFixed(2)}`,
      keywords: `backtest ${bt.symbol} ${bt.name || ''} ${bt.timeframe} ${bt.id}`,
      onSelect: () => {
        router.push(`/backtests?run=${encodeURIComponent(bt.id)}`)
        onClose()
      },
    }))

    const deploymentItems: CommandItem[] = deployments.map((dep) => ({
      id: `dep-${dep.deployment_id}`,
      category: 'Deployment',
      label: `${dep.symbol} · ${dep.mode} (${dep.status})`,
      hint: dep.broker_id,
      keywords: `live paper deployment ${dep.symbol} ${dep.mode} ${dep.broker_id} ${dep.status}`,
      onSelect: () => {
        router.push(`/live/${dep.deployment_id}`)
        onClose()
      },
    }))

    const symbolItems: CommandItem[] = GLOBAL_WATCHLIST_GROUPS.flatMap((group) =>
      group.items.map((entry) => ({
        id: `sym-${entry.symbol}`,
        category: group.market,
        label: `${entry.symbol} — ${entry.name}`,
        hint: group.market,
        keywords: `${entry.symbol} ${entry.name} ${group.market}`,
        onSelect: () => {
          onSelectSymbol(entry.symbol)
          onClose()
        },
      })),
    )

    const all = [...actions, ...projectItems, ...deploymentItems, ...backtestItems, ...symbolItems]
    return filterCommandItems(all, query, onSelectSymbol, onClose)
  }, [
    backtests,
    deployments,
    killSwitchEngaged,
    onClose,
    onOpenAiStrategist,
    onRunBacktest,
    onSelectSymbol,
    onSwitchEnvironment,
    onToggleKillSwitch,
    projects,
    query,
    router,
    theme,
    toggleTheme,
  ])

  const boundedIndex = items.length > 0 ? Math.min(activeIndex, items.length - 1) : 0

  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-[var(--bg-overlay)] px-4 pt-20 backdrop-blur-[2px]"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Command Palette"
    >
      <div
        className="w-full max-w-2xl overflow-hidden rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface)]"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2 border-b border-[var(--ql-border)] px-3.5 py-3">
          <Search className="h-4 w-4 text-[var(--ql-muted)]" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value)
              setActiveIndex(0)
            }}
            onKeyDown={(e) => {
              if (e.key === 'Escape') {
                e.preventDefault()
                onClose()
              } else if (e.key === 'ArrowDown') {
                e.preventDefault()
                setActiveIndex((prev) => (items.length > 0 ? (prev + 1) % items.length : 0))
              } else if (e.key === 'ArrowUp') {
                e.preventDefault()
                setActiveIndex((prev) =>
                  items.length > 0 ? (prev - 1 + items.length) % items.length : 0,
                )
              } else if (e.key === 'Enter' && items[boundedIndex]) {
                e.preventDefault()
                items[boundedIndex].onSelect()
              }
            }}
            placeholder="Jump to symbol, project, backtest, live deployment, or theme..."
            className="w-full bg-transparent font-mono text-xs text-[var(--ql-text)] placeholder-[var(--ql-muted)] outline-none"
          />
          <kbd className="rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--ql-muted)]">
            ESC
          </kbd>
        </div>

        <div className="max-h-96 overflow-y-auto p-1.5">
          {items.length === 0 ? (
            <p className="px-3 py-6 text-center font-mono text-xs text-[var(--ql-muted)]">
              No matching commands, projects, or symbols.
            </p>
          ) : (
            items.map((item, idx) => {
              const selected = idx === boundedIndex
              return (
                <button
                  key={item.id}
                  type="button"
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={item.onSelect}
                  className={`flex w-full items-center justify-between rounded px-2.5 py-2 text-left text-xs transition ${
                    selected
                      ? 'bg-[color-mix(in_srgb,var(--accent-blue)_18%,transparent)] text-[var(--ql-text)] ring-1 ring-[color-mix(in_srgb,var(--accent-blue)_40%,transparent)]'
                      : 'text-[var(--ql-text)] hover:bg-[var(--ql-bg)]'
                  }`}
                >
                  <div className="flex min-w-0 items-center gap-2.5">
                    {item.category === 'Risk' ? (
                      <AlertOctagon className="h-3.5 w-3.5 shrink-0 text-[var(--accent-amber)]" />
                    ) : item.category === 'Project' ? (
                      <FolderOpen className="h-3.5 w-3.5 shrink-0 text-[var(--accent-blue)]" />
                    ) : item.category === 'Backtest' ? (
                      <BarChart3 className="h-3.5 w-3.5 shrink-0 text-[var(--accent-emerald)]" />
                    ) : item.category === 'Deployment' ? (
                      <Activity className="h-3.5 w-3.5 shrink-0 text-[var(--accent-amber)]" />
                    ) : item.id === 'act-open-ai' ? (
                      <BrainCircuit className="h-3.5 w-3.5 shrink-0 text-[var(--accent-cyan)]" />
                    ) : item.id === 'act-run-backtest' ? (
                      <Play className="h-3.5 w-3.5 shrink-0 text-[var(--accent-blue)]" />
                    ) : item.category === 'Environment' ? (
                      <Layers className="h-3.5 w-3.5 shrink-0 text-[var(--accent-cyan)]" />
                    ) : item.id === 'act-brokers' ? (
                      <KeyRound className="h-3.5 w-3.5 shrink-0 text-[var(--ql-muted)]" />
                    ) : item.id === 'act-theme' ? (
                      theme === 'dark' ? (
                        <Sun className="h-3.5 w-3.5 shrink-0 text-[var(--accent-amber)]" />
                      ) : (
                        <Moon className="h-3.5 w-3.5 shrink-0 text-[var(--accent-blue)]" />
                      )
                    ) : (
                      <TrendingUp className="h-3.5 w-3.5 shrink-0 text-[var(--accent-cyan)]" />
                    )}
                    <span className="truncate font-mono text-xs">{item.label}</span>
                  </div>
                  <span className="ml-3 shrink-0 font-mono text-[10px] uppercase tabular-nums text-[var(--ql-muted)]">
                    {item.hint}
                  </span>
                </button>
              )
            })
          )}
        </div>
      </div>
    </div>
  )
}
