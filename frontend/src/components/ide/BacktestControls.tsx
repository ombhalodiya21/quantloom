'use client'

import { Loader2, Play } from 'lucide-react'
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

const COMMISSION_OPTIONS: { value: CommissionModel; label: string }[] = [
  { value: 'binance_spot', label: 'Binance Spot (0.10%)' },
  { value: 'kotak_neo_equity', label: 'Kotak Neo Eq (₹0 + Taxes)' },
  { value: 'kotak_neo_fno', label: 'Kotak Neo F&O (₹0 + Taxes)' },
  { value: 'custom', label: 'Custom (%)' },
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
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-[var(--ql-border)] bg-[var(--ql-bg)] px-3 py-1.5 text-xs">
      <div className="flex items-center gap-1">
        <label className="font-mono text-[10px] uppercase text-[var(--ql-muted)]" htmlFor="bt-symbol">
          Symbol
        </label>
        <input
          id="bt-symbol"
          list="ql-backtest-symbols"
          value={symbol}
          onChange={(e) => onSymbolChange(e.target.value.toUpperCase())}
          className="w-28 rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2 py-1 font-mono text-xs text-[var(--ql-text)] outline-none focus:border-[var(--accent-cyan)]"
        />
        <datalist id="ql-backtest-symbols">
          {symbols.map((sym) => (
            <option key={sym} value={sym} />
          ))}
        </datalist>
      </div>

      <div className="flex items-center gap-1">
        <label className="font-mono text-[10px] uppercase text-[var(--ql-muted)]" htmlFor="bt-tf">
          TF
        </label>
        <select
          id="bt-tf"
          value={timeframe}
          onChange={(e) => onTimeframeChange(e.target.value as MarketTimeframe)}
          className="rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-1.5 py-1 font-mono text-xs text-[var(--ql-text)] outline-none focus:border-[var(--accent-cyan)]"
        >
          {TIMEFRAMES.map((tf) => (
            <option key={tf} value={tf}>
              {tf}
            </option>
          ))}
        </select>
      </div>

      <div className="flex items-center gap-1">
        <label className="font-mono text-[10px] uppercase text-[var(--ql-muted)]" htmlFor="bt-start">
          From
        </label>
        <input
          id="bt-start"
          type="date"
          value={startDate}
          onChange={(e) => onStartDateChange(e.target.value)}
          className="rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-1.5 py-1 font-mono text-[11px] text-[var(--ql-text)] outline-none focus:border-[var(--accent-cyan)]"
        />
      </div>

      <div className="flex items-center gap-1">
        <label className="font-mono text-[10px] uppercase text-[var(--ql-muted)]" htmlFor="bt-end">
          To
        </label>
        <input
          id="bt-end"
          type="date"
          value={endDate}
          onChange={(e) => onEndDateChange(e.target.value)}
          className="rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-1.5 py-1 font-mono text-[11px] text-[var(--ql-text)] outline-none focus:border-[var(--accent-cyan)]"
        />
      </div>

      <div className="flex items-center gap-1">
        <label className="font-mono text-[10px] uppercase text-[var(--ql-muted)]" htmlFor="bt-cap">
          Cap
        </label>
        <input
          id="bt-cap"
          type="number"
          min={100}
          step={1000}
          value={initialCapital}
          onChange={(e) => onInitialCapitalChange(Math.max(100, Number(e.target.value) || 100000))}
          className="w-24 rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2 py-1 font-mono text-xs text-[var(--ql-text)] outline-none focus:border-[var(--accent-cyan)]"
        />
      </div>

      <div className="flex items-center gap-1">
        <label className="font-mono text-[10px] uppercase text-[var(--ql-muted)]" htmlFor="bt-slip">
          Slip(bps)
        </label>
        <input
          id="bt-slip"
          type="number"
          min={0}
          max={500}
          step={1}
          value={slippageBps}
          onChange={(e) => onSlippageBpsChange(Math.max(0, Number(e.target.value) || 0))}
          className="w-16 rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2 py-1 font-mono text-xs text-[var(--ql-text)] outline-none focus:border-[var(--accent-cyan)]"
        />
      </div>

      <div className="flex items-center gap-1">
        <label className="font-mono text-[10px] uppercase text-[var(--ql-muted)]" htmlFor="bt-comm">
          Fee
        </label>
        <select
          id="bt-comm"
          value={commissionModel}
          onChange={(e) => onCommissionModelChange(e.target.value as CommissionModel)}
          className="rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2 py-1 font-mono text-[11px] text-[var(--ql-text)] outline-none focus:border-[var(--accent-cyan)]"
        >
          {COMMISSION_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
        {commissionModel === 'custom' && (
          <input
            aria-label="Custom commission percentage"
            type="number"
            min={0}
            max={5}
            step={0.01}
            value={commissionPct}
            onChange={(e) => onCommissionPctChange(Math.max(0, Number(e.target.value) || 0))}
            className="w-16 rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-1.5 py-1 font-mono text-xs text-[var(--ql-text)] outline-none focus:border-[var(--accent-cyan)]"
          />
        )}
      </div>

      <button
        type="button"
        disabled={running || disabled}
        onClick={onRunBacktest}
        className="ml-auto inline-flex items-center gap-1.5 rounded bg-[var(--accent-blue)] px-3 py-1 font-semibold text-[var(--text-on-accent)] transition hover:bg-[var(--accent-blue)] disabled:cursor-not-allowed disabled:opacity-50"
      >
        {running ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
        <span>{running ? 'Running Backtest...' : 'Run Backtest'}</span>
      </button>
    </div>
  )
}
