'use client'

import { useState } from 'react'
import { Pause, Play, RefreshCw, Rocket, Square } from 'lucide-react'
import type {
  LiveTick,
  PaperAccountSnapshot,
  PaperBrokerMode,
  PaperCurrency,
  PaperOrderCreateRequest,
  PaperOrderType,
  PaperStrategyRun,
} from '@/lib/types'
import { BracketOrderModal } from '../trading/BracketOrderModal'

interface QuickTradeTicketProps {
  symbol: string
  latestTick: LiveTick | null
  account: PaperAccountSnapshot | null
  activeStrategyRun: PaperStrategyRun | null
  ticks: Record<string, LiveTick>
  disabled?: boolean
  orderBusy: boolean
  strategyBusy: boolean
  feedback: { kind: 'ok' | 'err'; text: string } | null
  onSubmitOrder: (payload: PaperOrderCreateRequest) => Promise<void>
  onSwitchBrokerMode: (mode: PaperBrokerMode, currency?: PaperCurrency) => Promise<void>
  onResetAccount: (currency: PaperCurrency, brokerMode: PaperBrokerMode) => Promise<void>
  onDeployStrategy: () => Promise<void>
  onPauseStrategy: (runId: string) => Promise<void>
  onResumeStrategy: (runId: string) => Promise<void>
  onStopStrategy: (runId: string) => Promise<void>
  onBracketPreview?: (entry: string | null, takeProfit: string | null, stopLoss: string | null) => void
}

function currencySymbol(curr: string | undefined): string {
  return curr === 'INR' ? '₹' : '$'
}

export function QuickTradeTicket({
  symbol,
  latestTick,
  account,
  activeStrategyRun,
  ticks,
  disabled = false,
  orderBusy,
  strategyBusy,
  feedback,
  onSubmitOrder,
  onSwitchBrokerMode,
  onResetAccount,
  onDeployStrategy,
  onPauseStrategy,
  onResumeStrategy,
  onStopStrategy,
  onBracketPreview,
}: QuickTradeTicketProps) {
  const [bracketOpen, setBracketOpen] = useState(false)
  const [side, setSide] = useState<'BUY' | 'SELL'>('BUY')
  const [orderType, setOrderType] = useState<PaperOrderType>('MARKET')
  const [qty, setQty] = useState<string>('1')
  const [limitPrice, setLimitPrice] = useState<string>('')
  const [stopPrice, setStopPrice] = useState<string>('')
  const [takeProfitPrice, setTakeProfitPrice] = useState<string>('')
  const [stopLossPrice, setStopLossPrice] = useState<string>('')

  const curr = account?.currency ?? 'USD'
  const sign = currencySymbol(curr)
  const brokerMode: PaperBrokerMode = account?.broker_mode ?? 'quantloom_local'

  const liveUnrealized = (account?.positions ?? []).reduce((acc, pos) => {
    const liveMark = ticks[pos.symbol]?.price ?? pos.mark_price
    const uPnl =
      pos.side === 'LONG'
        ? (liveMark - pos.avg_entry_price) * pos.qty
        : (pos.avg_entry_price - liveMark) * pos.qty
    return acc + uPnl
  }, 0)

  const liveEquity =
    (account?.cash_balance ?? 100000) +
    (account?.positions ?? []).reduce((acc, pos) => {
      const liveMark = ticks[pos.symbol]?.price ?? pos.mark_price
      const signed = pos.side === 'LONG' ? pos.qty : -pos.qty
      return acc + signed * liveMark
    }, 0)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const parsedQty = Number(qty)
    if (!Number.isFinite(parsedQty) || parsedQty <= 0) return

    await onSubmitOrder({
      symbol,
      side,
      order_type: orderType,
      qty: parsedQty,
      limit_price:
        (orderType === 'LIMIT' || orderType === 'BRACKET') && limitPrice
          ? Number(limitPrice)
          : null,
      stop_price: orderType === 'STOP_LOSS' && stopPrice ? Number(stopPrice) : null,
      take_profit_price:
        orderType === 'BRACKET' && takeProfitPrice ? Number(takeProfitPrice) : null,
      stop_loss_price:
        orderType === 'BRACKET' && stopLossPrice ? Number(stopLossPrice) : null,
      broker_mode: brokerMode,
    })
  }

  return (
    <aside className="flex h-full min-h-0 flex-col overflow-y-auto bg-[var(--ql-surface)] p-3 text-xs">
      {/* Broker Mode & Virtual Balance Header */}
      <div className="space-y-2 border-b border-[var(--ql-border)] pb-3">
        <div className="flex items-center justify-between gap-2">
          <span className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--accent-cyan)]">
            Paper Execution Console
          </span>
          <div className="flex items-center gap-1">
            <select
              aria-label="Paper currency"
              value={curr}
              onChange={(e) => onSwitchBrokerMode(brokerMode, e.target.value as PaperCurrency)}
              className="rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-1.5 py-0.5 font-mono text-[11px] text-[var(--ql-text)]"
            >
              <option value="USD">USD ($)</option>
              <option value="INR">INR (₹)</option>
            </select>
            <button
              type="button"
              title="Reset paper account balance & orders"
              onClick={() => onResetAccount(curr as PaperCurrency, brokerMode)}
              className="inline-flex items-center gap-1 rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-0.5 font-mono text-[11px] text-[var(--ql-muted)] transition hover:text-[var(--ql-text)]"
            >
              <RefreshCw className="h-3 w-3" />
              <span>Reset</span>
            </button>
          </div>
        </div>

        <div>
          <label
            htmlFor="paper-broker-mode"
            className="mb-1 block font-mono text-[10px] uppercase text-[var(--ql-muted)]"
          >
            Execution Venue
          </label>
          <select
            id="paper-broker-mode"
            value={brokerMode}
            onChange={(e) => onSwitchBrokerMode(e.target.value as PaperBrokerMode)}
            className="w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1 font-mono text-xs text-[var(--ql-text)] outline-none focus:border-[var(--accent-cyan)]"
          >
            <option value="quantloom_local">QuantLoom Local Paper Ledger</option>
            <option value="binance_testnet">Binance Spot Testnet</option>
            <option value="alpaca_paper">Alpaca Paper Trading API</option>
          </select>
        </div>

        <div className="grid grid-cols-2 gap-2 font-mono">
          <div className="rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1.5">
            <div className="text-[10px] uppercase text-[var(--ql-muted)]">Equity</div>
            <div className="text-sm font-semibold text-[var(--ql-text)]">
              {sign}
              {liveEquity.toLocaleString(undefined, { maximumFractionDigits: 2 })}
            </div>
          </div>
          <div className="rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1.5">
            <div className="text-[10px] uppercase text-[var(--ql-muted)]">Cash</div>
            <div className="text-sm font-semibold text-[var(--ql-text)]">
              {sign}
              {(account?.cash_balance ?? 100000).toLocaleString(undefined, {
                maximumFractionDigits: 2,
              })}
            </div>
          </div>
          <div className="rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1">
            <div className="text-[10px] uppercase text-[var(--ql-muted)]">Unrealized PnL</div>
            <div
              className={`text-xs font-semibold ${
                liveUnrealized >= 0 ? 'text-[var(--accent-cyan)]' : 'text-[var(--accent-amber)]'
              }`}
            >
              {liveUnrealized >= 0 ? '+' : ''}
              {sign}
              {liveUnrealized.toFixed(2)}
            </div>
          </div>
          <div className="rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1">
            <div className="text-[10px] uppercase text-[var(--ql-muted)]">Realized PnL</div>
            <div
              className={`text-xs font-semibold ${
                (account?.realized_pnl ?? 0) >= 0 ? 'text-[var(--accent-cyan)]' : 'text-[var(--accent-amber)]'
              }`}
            >
              {(account?.realized_pnl ?? 0) >= 0 ? '+' : ''}
              {sign}
              {(account?.realized_pnl ?? 0).toFixed(2)}
            </div>
          </div>
        </div>
      </div>

      {/* Quick-Trade Order Ticket */}
      <form onSubmit={handleSubmit} className="mt-3 space-y-2.5 border-b border-[var(--ql-border)] pb-3">
        <div className="flex items-center justify-between font-mono text-[11px]">
          <span className="font-semibold text-[var(--ql-text)]">Quick-Trade Ticket • {symbol}</span>
          {latestTick && (
            <span className="text-[var(--ql-muted)]">
              Mark <strong className="text-[var(--accent-cyan)]">{latestTick.price.toFixed(2)}</strong>
            </span>
          )}
        </div>

        <div className="grid grid-cols-2 gap-1 rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] p-0.5 font-mono text-xs">
          <button
            type="button"
            onClick={() => setSide('BUY')}
            className={`rounded py-1 font-semibold transition ${
              side === 'BUY'
                ? 'bg-[var(--accent-cyan)] text-[var(--bg-canvas)]'
                : 'text-[var(--ql-muted)] hover:text-[var(--ql-text)]'
            }`}
          >
            BUY
          </button>
          <button
            type="button"
            onClick={() => setSide('SELL')}
            className={`rounded py-1 font-semibold transition ${
              side === 'SELL'
                ? 'bg-[var(--accent-amber)] text-[var(--bg-canvas)]'
                : 'text-[var(--ql-muted)] hover:text-[var(--ql-text)]'
            }`}
          >
            SELL
          </button>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <div>
            <label
              htmlFor="qt-order-type"
              className="mb-1 block font-mono text-[10px] uppercase text-[var(--ql-muted)]"
            >
              Order Type
            </label>
            <select
              id="qt-order-type"
              value={orderType}
              onChange={(e) => setOrderType(e.target.value as PaperOrderType)}
              className="w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1 font-mono text-xs text-[var(--ql-text)]"
            >
              <option value="MARKET">MARKET</option>
              <option value="LIMIT">LIMIT</option>
              <option value="STOP_LOSS">STOP LOSS</option>
              <option value="BRACKET">BRACKET (OCO)</option>
            </select>
          </div>
          <div>
            <label
              htmlFor="qt-qty"
              className="mb-1 block font-mono text-[10px] uppercase text-[var(--ql-muted)]"
            >
              Quantity
            </label>
            <input
              id="qt-qty"
              type="number"
              min="0.0001"
              step="any"
              value={qty}
              onChange={(e) => setQty(e.target.value)}
              className="w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1 font-mono text-xs text-[var(--ql-text)]"
            />
          </div>
        </div>

        <div className="flex flex-wrap gap-1 font-mono text-[10px]">
          {['0.1', '1', '10', '50'].map((preset) => (
            <button
              key={preset}
              type="button"
              onClick={() => setQty(preset)}
              className="rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-0.5 text-[var(--ql-muted)] hover:text-[var(--ql-text)]"
            >
              {preset}
            </button>
          ))}
        </div>

        <button type="button" onClick={() => setBracketOpen(true)} className="w-full rounded border border-[color-mix(in_srgb,var(--accent-blue)_45%,transparent)] bg-[color-mix(in_srgb,var(--accent-blue)_8%,transparent)] py-1.5 font-mono text-[10px] font-semibold text-[var(--accent-blue)] hover:bg-[color-mix(in_srgb,var(--accent-blue)_14%,transparent)]">Open Visual Bracket / OCO Builder</button>

        {(orderType === 'LIMIT' || orderType === 'BRACKET') && (
          <div>
            <label
              htmlFor="qt-limit"
              className="mb-1 block font-mono text-[10px] uppercase text-[var(--ql-muted)]"
            >
              {orderType === 'BRACKET' ? 'Limit Entry (optional, blank = Market)' : 'Limit Price'}
            </label>
            <input
              id="qt-limit"
              type="number"
              step="any"
              placeholder={latestTick ? latestTick.price.toFixed(2) : '0.00'}
              value={limitPrice}
              onChange={(e) => setLimitPrice(e.target.value)}
              className="w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1 font-mono text-xs text-[var(--ql-text)]"
            />
          </div>
        )}

        {orderType === 'STOP_LOSS' && (
          <div>
            <label
              htmlFor="qt-stop"
              className="mb-1 block font-mono text-[10px] uppercase text-[var(--ql-muted)]"
            >
              Stop Trigger Price
            </label>
            <input
              id="qt-stop"
              type="number"
              step="any"
              placeholder={latestTick ? latestTick.price.toFixed(2) : '0.00'}
              value={stopPrice}
              onChange={(e) => setStopPrice(e.target.value)}
              className="w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1 font-mono text-xs text-[var(--ql-text)]"
            />
          </div>
        )}

        {orderType === 'BRACKET' && (
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label
                htmlFor="qt-tp"
                className="mb-1 block font-mono text-[10px] uppercase text-[var(--ql-muted)]"
              >
                Take Profit
              </label>
              <input
                id="qt-tp"
                type="number"
                step="any"
                placeholder="TP Price"
                value={takeProfitPrice}
                onChange={(e) => setTakeProfitPrice(e.target.value)}
                className="w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1 font-mono text-xs text-[var(--ql-text)]"
              />
            </div>
            <div>
              <label
                htmlFor="qt-sl"
                className="mb-1 block font-mono text-[10px] uppercase text-[var(--ql-muted)]"
              >
                Stop Loss
              </label>
              <input
                id="qt-sl"
                type="number"
                step="any"
                placeholder="SL Price"
                value={stopLossPrice}
                onChange={(e) => setStopLossPrice(e.target.value)}
                className="w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1 font-mono text-xs text-[var(--ql-text)]"
              />
            </div>
          </div>
        )}

        <button
          type="submit"
          disabled={disabled || orderBusy}
          className={`w-full rounded py-1.5 font-mono text-xs font-semibold transition disabled:opacity-50 ${
            side === 'BUY'
              ? 'bg-[var(--accent-cyan)] text-[var(--bg-canvas)] hover:brightness-110'
              : 'bg-[var(--accent-amber)] text-[var(--bg-canvas)] hover:brightness-110'
          }`}
        >
          {orderBusy ? 'Submitting...' : `Submit ${side} ${orderType}`}
        </button>

        {feedback && (
          <div
            className={`rounded border px-2 py-1 font-mono text-[11px] ${
              feedback.kind === 'ok'
                ? 'border-[color-mix(in_srgb,var(--accent-cyan)_40%,transparent)] bg-[color-mix(in_srgb,var(--accent-cyan)_10%,transparent)] text-[var(--accent-cyan)]'
                : 'border-[color-mix(in_srgb,var(--accent-amber)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)] text-[var(--accent-amber)]'
            }`}
          >
            {feedback.text}
          </div>
        )}
      </form>

      {/* Paper-Live Strategy Runner Controls */}
      <div className="mt-3 space-y-2">
        <div className="flex items-center justify-between font-mono text-[11px]">
          <span className="font-semibold text-[var(--ql-text)]">Paper-Live Strategy</span>
          {activeStrategyRun && (
            <span
              className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                activeStrategyRun.status === 'RUNNING'
                  ? 'bg-[color-mix(in_srgb,var(--accent-cyan)_15%,transparent)] text-[var(--accent-cyan)]'
                  : activeStrategyRun.status === 'PAUSED'
                    ? 'bg-[color-mix(in_srgb,var(--accent-amber)_15%,transparent)] text-[var(--accent-amber)]'
                    : 'bg-[var(--ql-bg)] text-[var(--ql-muted)]'
              }`}
            >
              {activeStrategyRun.status}
            </span>
          )}
        </div>

        <button
          type="button"
          disabled={disabled || strategyBusy}
          onClick={onDeployStrategy}
          className="flex w-full items-center justify-center gap-1.5 rounded bg-[var(--accent-blue)] py-1.5 font-mono text-xs font-semibold text-[var(--text-on-accent)] transition hover:bg-[var(--accent-blue)] disabled:opacity-50"
        >
          <Rocket className="h-3.5 w-3.5" />
          <span>{strategyBusy ? 'Deploying...' : 'Deploy IDE Script to Paper Live'}</span>
        </button>

        {activeStrategyRun && activeStrategyRun.status !== 'STOPPED' && (
          <div className="grid grid-cols-2 gap-1.5 font-mono text-[11px]">
            {activeStrategyRun.status === 'RUNNING' ? (
              <button
                type="button"
                onClick={() => onPauseStrategy(activeStrategyRun.run_id)}
                className="inline-flex items-center justify-center gap-1 rounded border border-[color-mix(in_srgb,var(--accent-amber)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)] py-1 text-[var(--accent-amber)] hover:bg-[color-mix(in_srgb,var(--accent-amber)_20%,transparent)]"
              >
                <Pause className="h-3 w-3" />
                <span>Pause</span>
              </button>
            ) : (
              <button
                type="button"
                onClick={() => onResumeStrategy(activeStrategyRun.run_id)}
                className="inline-flex items-center justify-center gap-1 rounded border border-[color-mix(in_srgb,var(--accent-cyan)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-cyan)_10%,transparent)] py-1 text-[var(--accent-cyan)] hover:bg-[color-mix(in_srgb,var(--accent-cyan)_20%,transparent)]"
              >
                <Play className="h-3 w-3" />
                <span>Resume</span>
              </button>
            )}
            <button
              type="button"
              onClick={() => onStopStrategy(activeStrategyRun.run_id)}
              className="inline-flex items-center justify-center gap-1 rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] py-1 text-[var(--ql-muted)] hover:text-[var(--ql-text)]"
            >
              <Square className="h-3 w-3" />
              <span>Stop</span>
            </button>
          </div>
        )}
      </div>

      <BracketOrderModal
        open={bracketOpen}
        symbol={symbol}
        lastPrice={latestTick?.price ?? null}
        account={account}
        defaultSide={side}
        disabled={disabled || orderBusy}
        onClose={() => setBracketOpen(false)}
        onSubmit={onSubmitOrder}
        onPreview={onBracketPreview}
      />
    </aside>
  )
}
