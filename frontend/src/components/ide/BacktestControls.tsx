'use client'

import { useEffect, useRef, useState } from 'react'
import { ChevronDown, Loader2, Play, SlidersHorizontal } from 'lucide-react'
import type { CommissionModel, MarketTimeframe } from '@/lib/types'

interface BacktestControlsProps {
  symbol: string
  symbols: string[]
  timeframe: MarketTimeframe
  startDate: string
  endDate: string
  initialCapital: number
  slippageBps: number
  commissionModel: CommissionModel
  commissionPct: number
  running: boolean
  disabled?: boolean
  onSymbolChange: (symbol: string) => void
  onTimeframeChange: (timeframe: MarketTimeframe) => void
  onStartDateChange: (value: string) => void
  onEndDateChange: (value: string) => void
  onInitialCapitalChange: (value: number) => void
  onSlippageBpsChange: (value: number) => void
  onCommissionModelChange: (value: CommissionModel) => void
  onCommissionPctChange: (value: number) => void
  onRunBacktest: () => void
}

const TIMEFRAMES: MarketTimeframe[] = ['1m', '5m', '15m', '1h', '1d']

const COMMISSION_OPTIONS: { value: CommissionModel; short: string; label: string }[] = [
  { value: 'binance_spot', short: 'Binance', label: 'Binance Spot (0.10%)' },
  { value: 'kotak_neo_equity', short: 'Kotak Eq', label: 'Kotak Neo Eq (₹0 + Taxes)' },
  { value: 'kotak_neo_fno', short: 'Kotak F&O', label: 'Kotak Neo F&O (₹0 + Taxes)' },
  { value: 'custom', short: 'Custom', label: 'Custom (%)' },
]

export function BacktestControls({
  symbol,
  symbols,
  timeframe,
  startDate,
  endDate,
  initialCapital,
  slippageBps,
  commissionModel,
  commissionPct,
  running,
  disabled = false,
  onSymbolChange,
  onTimeframeChange,
  onStartDateChange,
  onEndDateChange,
  onInitialCapitalChange,
  onSlippageBpsChange,
  onCommissionModelChange,
  onCommissionPctChange,
  onRunBacktest,
}: BacktestControlsProps) {
  const [paramsOpen, setParamsOpen] = useState(false)
  const popoverRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!paramsOpen) return undefined
    const handleOutside = (event: MouseEvent) => {
      if (popoverRef.current && !popoverRef.current.contains(event.target as Node)) {
        setParamsOpen(false)
      }
    }
    const handleEsc = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setParamsOpen(false)
    }
    document.addEventListener('mousedown', handleOutside)
    document.addEventListener('keydown', handleEsc)
    return () => {
      document.removeEventListener('mousedown', handleOutside)
      document.removeEventListener('keydown', handleEsc)
    }
  }, [paramsOpen])

  const feeShort =
    COMMISSION_OPTIONS.find((opt) => opt.value === commissionModel)?.short ?? 'Custom'

  return (
    <div className="relative flex h-10 min-w-0 max-w-full shrink-0 items-center justify-between gap-2 border-b border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-xs">
      <div className="flex min-w-0 flex-1 items-center gap-2 overflow-x-auto whitespace-nowrap">
        <div className="flex items-center gap-1.5">
          <label
            className="font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]"
            htmlFor="bt-symbol"
          >
            Symbol
          </label>
          <input
            id="bt-symbol"
            list="ql-backtest-symbols"
            value={symbol}
            onChange={(e) => onSymbolChange(e.target.value.toUpperCase())}
            className="h-7 w-28 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 font-mono text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
          />
          <datalist id="ql-backtest-symbols">
            {symbols.map((sym) => (
              <option key={sym} value={sym} />
            ))}
          </datalist>
        </div>

        <div className="flex items-center gap-1.5">
          <label
            className="font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]"
            htmlFor="bt-tf"
          >
            TF
          </label>
          <select
            id="bt-tf"
            value={timeframe}
            onChange={(e) => onTimeframeChange(e.target.value as MarketTimeframe)}
            className="h-7 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 font-mono text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
          >
            {TIMEFRAMES.map((tf) => (
              <option key={tf} value={tf}>
                {tf}
              </option>
            ))}
          </select>
        </div>

        {/* Progressive Disclosure Parameters Popover */}
        <div ref={popoverRef} className="relative">
          <button
            type="button"
            aria-expanded={paramsOpen}
            onClick={() => setParamsOpen((prev) => !prev)}
            className={`inline-flex h-7 items-center gap-1.5 rounded border px-2 font-mono text-[11px] tabular-nums transition sm:gap-2 sm:px-2.5 ${
              paramsOpen
                ? 'border-[var(--accent-blue)] bg-[var(--bg-surface)] text-[var(--text-primary)]'
                : 'border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-muted)] hover:border-[var(--accent-blue)] hover:text-[var(--text-primary)]'
            }`}
          >
            <SlidersHorizontal className="h-3 w-3" />
            <span className="sm:hidden">Params</span>
            <span className="hidden sm:inline">
              {startDate.slice(2)} → {endDate.slice(2)}
            </span>
            <span className="hidden text-[var(--border-subtle)] sm:inline">|</span>
            <span className="hidden sm:inline">{initialCapital.toLocaleString()}</span>
            <span className="hidden text-[var(--border-subtle)] md:inline">|</span>
            <span className="hidden md:inline">{slippageBps}bps</span>
            <span className="hidden text-[var(--border-subtle)] md:inline">|</span>
            <span className="hidden md:inline">{feeShort}</span>
            <ChevronDown className="h-3 w-3" />
          </button>

          {paramsOpen && (
            <div className="absolute left-0 top-8 z-40 w-[380px] rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 shadow-lg">
              <div className="mb-3 flex items-center justify-between border-b border-[var(--border-subtle)] pb-2">
                <span className="font-mono text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  Backtest Parameters &amp; Friction
                </span>
                <button
                  type="button"
                  onClick={() => setParamsOpen(false)}
                  className="font-mono text-[10px] text-[var(--accent-blue)] hover:underline"
                >
                  Done
                </button>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <label className="flex flex-col gap-1">
                  <span className="font-mono text-[10px] uppercase text-[var(--text-muted)]">
                    Start Date
                  </span>
                  <input
                    id="bt-start"
                    type="date"
                    value={startDate}
                    onChange={(e) => onStartDateChange(e.target.value)}
                    className="h-8 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 font-mono text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
                  />
                </label>
                <label className="flex flex-col gap-1">
                  <span className="font-mono text-[10px] uppercase text-[var(--text-muted)]">
                    End Date
                  </span>
                  <input
                    id="bt-end"
                    type="date"
                    value={endDate}
                    onChange={(e) => onEndDateChange(e.target.value)}
                    className="h-8 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 font-mono text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
                  />
                </label>
                <label className="flex flex-col gap-1">
                  <span className="font-mono text-[10px] uppercase text-[var(--text-muted)]">
                    Initial Capital
                  </span>
                  <input
                    id="bt-cap"
                    type="number"
                    min={100}
                    step={1000}
                    value={initialCapital}
                    onChange={(e) =>
                      onInitialCapitalChange(Math.max(100, Number(e.target.value) || 100000))
                    }
                    className="h-8 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 font-mono text-xs tabular-nums text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
                  />
                </label>
                <label className="flex flex-col gap-1">
                  <span className="font-mono text-[10px] uppercase text-[var(--text-muted)]">
                    Slippage (bps)
                  </span>
                  <input
                    id="bt-slip"
                    type="number"
                    min={0}
                    max={500}
                    step={1}
                    value={slippageBps}
                    onChange={(e) =>
                      onSlippageBpsChange(Math.max(0, Number(e.target.value) || 0))
                    }
                    className="h-8 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 font-mono text-xs tabular-nums text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
                  />
                </label>
                <label className="col-span-2 flex flex-col gap-1">
                  <span className="font-mono text-[10px] uppercase text-[var(--text-muted)]">
                    Fee &amp; Statutory Tax Model
                  </span>
                  <select
                    id="bt-comm"
                    value={commissionModel}
                    onChange={(e) => onCommissionModelChange(e.target.value as CommissionModel)}
                    className="h-8 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 font-mono text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
                  >
                    {COMMISSION_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </label>
                {commissionModel === 'custom' && (
                  <label className="col-span-2 flex flex-col gap-1">
                    <span className="font-mono text-[10px] uppercase text-[var(--text-muted)]">
                      Custom Fee (%)
                    </span>
                    <input
                      aria-label="Custom commission percentage"
                      type="number"
                      min={0}
                      max={5}
                      step={0.01}
                      value={commissionPct}
                      onChange={(e) =>
                        onCommissionPctChange(Math.max(0, Number(e.target.value) || 0))
                      }
                      className="h-8 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 font-mono text-xs tabular-nums text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
                    />
                  </label>
                )}
              </div>
            </div>
          )}
        </div>
      </div>

      <button
        type="button"
        disabled={running || disabled}
        onClick={onRunBacktest}
        className="inline-flex h-7 shrink-0 items-center gap-1.5 whitespace-nowrap rounded bg-[var(--accent-brand)] px-3 text-xs font-semibold text-[var(--text-on-brand)] transition hover:bg-[var(--accent-brand-hover)] disabled:cursor-not-allowed disabled:opacity-50"
      >
        {running ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
        <span>{running ? 'Running...' : 'Run Backtest'}</span>
      </button>
    </div>
  )
}
