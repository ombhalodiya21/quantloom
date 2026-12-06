'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import { useRouter } from 'next/navigation'
import {
  AlertOctagon,
  BrainCircuit,
  KeyRound,
  Layers,
  Moon,
  Play,
  Search,
  Sun,
  TrendingUp,
} from 'lucide-react'
import type { EnvironmentMode } from '@/lib/types'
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
        label: theme === 'dark' ? 'Switch to Light Mode' : 'Switch to Dark Mode',
        hint: theme === 'dark' ? 'Light' : 'Dark',
        keywords: 'theme dark light mode colors',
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
      {
        id: 'act-gh-releases',
        category: 'GitHub',
        label: 'View GitHub Releases & Container Tags (v1.0.0)',
        hint: 'Releases / GHCR',
        keywords: 'github releases changelog docker ghcr v1.0.0',
        onSelect: () => {
          window.open(
            'https://github.com/ombhalodiya21/quantloom/releases',
            '_blank',
            'noopener,noreferrer'
          )
          onClose()
        },
      },
      {
        id: 'act-gh-codespaces',
        category: 'GitHub',
        label: 'Launch Cloud DevContainer in GitHub Codespaces',
        hint: 'Codespaces',
        keywords: 'github codespaces devcontainer cloud workspace',
        onSelect: () => {
          window.open(
            'https://codespaces.new/ombhalodiya21/quantloom',
            '_blank',
            'noopener,noreferrer'
          )
          onClose()
        },
      },
      {
        id: 'act-gh-issues',
        category: 'GitHub',
        label: 'Report Bug / Feature Request on GitHub',
        hint: 'Issues',
        keywords: 'github issues bug report feedback',
        onSelect: () => {
          window.open(
            'https://github.com/ombhalodiya21/quantloom/issues',
            '_blank',
            'noopener,noreferrer'
          )
          onClose()
        },
      },
    ]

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
      }))
    )

    const all = [...actions, ...symbolItems]
    const q = query.trim().toLowerCase()
    if (!q) return all

    const filtered = all.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        item.category.toLowerCase().includes(q) ||
        item.keywords.toLowerCase().includes(q)
    )

    const upper = query.trim().toUpperCase()
    if (upper && !filtered.some((item) => item.id === `sym-${upper}`)) {
      filtered.unshift({
        id: `sym-custom-${upper}`,
        category: 'Custom Ticker',
        label: `Jump to symbol: ${upper}`,
        hint: 'Load Chart',
        keywords: upper,
        onSelect: () => {
          onSelectSymbol(upper)
          onClose()
        },
      })
    }

    return filtered
  }, [
    killSwitchEngaged,
    onClose,
    onOpenAiStrategist,
    onRunBacktest,
    onSelectSymbol,
    onSwitchEnvironment,
    onToggleKillSwitch,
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
        className="w-full max-w-xl overflow-hidden rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface)] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2 border-b border-[var(--ql-border)] px-3 py-2.5">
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
                  items.length > 0 ? (prev - 1 + items.length) % items.length : 0
                )
              } else if (e.key === 'Enter' && items[boundedIndex]) {
                e.preventDefault()
                items[boundedIndex].onSelect()
              }
            }}
            placeholder="Jump to symbol (BTCUSDT, NVDA, RELIANCE.NS), switch mode, or run action..."
            className="w-full bg-transparent font-mono text-xs text-[var(--ql-text)] placeholder-[var(--ql-muted)] outline-none"
          />
          <kbd className="rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--ql-muted)]">
            ESC
          </kbd>
        </div>

        <div className="max-h-80 overflow-y-auto p-1.5">
          {items.length === 0 ? (
            <p className="px-3 py-6 text-center font-mono text-xs text-[var(--ql-muted)]">
              No matching commands or symbols.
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
                      ? 'bg-[color-mix(in_srgb,var(--accent-blue)_20%,transparent)] text-[var(--ql-text)] ring-1 ring-[color-mix(in_srgb,var(--accent-blue)_40%,transparent)]'
                      : 'text-[var(--ql-text)] hover:bg-[var(--ql-bg)]'
                  }`}
                >
                  <div className="flex items-center gap-2.5">
                    {item.category === 'Risk' ? (
                      <AlertOctagon className="h-3.5 w-3.5 text-[var(--accent-amber)]" />
                    ) : item.id === 'act-open-ai' ? (
                      <BrainCircuit className="h-3.5 w-3.5 text-[var(--accent-cyan)]" />
                    ) : item.id === 'act-run-backtest' ? (
                      <Play className="h-3.5 w-3.5 text-[var(--accent-blue)]" />
                    ) : item.category === 'Environment' ? (
                      <Layers className="h-3.5 w-3.5 text-[var(--accent-cyan)]" />
                    ) : item.id === 'act-brokers' ? (
                      <KeyRound className="h-3.5 w-3.5 text-[var(--ql-muted)]" />
                    ) : item.id === 'act-theme' ? (
                      theme === 'dark' ? (
                        <Sun className="h-3.5 w-3.5 text-[var(--accent-amber)]" />
                      ) : (
                        <Moon className="h-3.5 w-3.5 text-[var(--accent-blue)]" />
                      )
                    ) : (
                      <TrendingUp className="h-3.5 w-3.5 text-[var(--accent-cyan)]" />
                    )}
                    <span className="font-mono text-xs">{item.label}</span>
                  </div>
                  <span className="font-mono text-[10px] uppercase text-[var(--ql-muted)]">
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
