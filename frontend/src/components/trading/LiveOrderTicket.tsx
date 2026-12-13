'use client'

import { useMemo, useState } from 'react'
import { formatCurrency, formatPrice, getAssetPrecision, validateOrderSpec } from '@/lib/formatters'
import type { LiveOrderCreateRequest } from '@/lib/types'

export function LiveOrderTicket({
  symbol,
  referencePrice,
  disabled,
  feedStale = false,
  availableMargin = null,
  onRequestOrder,
}: {
  symbol: string
  referencePrice: number | null
  disabled: boolean
  feedStale?: boolean
  availableMargin?: number | null
  onRequestOrder: (order: LiveOrderCreateRequest) => void
}) {
  const [side, setSide] = useState<'BUY' | 'SELL'>('BUY')
  const [type, setType] = useState<'MARKET' | 'LIMIT' | 'STOP_LOSS'>('LIMIT')
  const [quantity, setQuantity] = useState('0.01')
  const [price, setPrice] = useState('')
  const [validity, setValidity] = useState<'DAY' | 'IOC' | 'GTC'>('DAY')

  const precision = useMemo(() => getAssetPrecision(symbol), [symbol])
  const parsedQty = Number(quantity)
  const effectivePrice =
    type === 'MARKET'
      ? Number(referencePrice ?? 0)
      : Number(price || referencePrice || 0)

  const validation = useMemo(
    () =>
      validateOrderSpec({
        symbol,
        qty: parsedQty,
        price: effectivePrice,
        orderType: type,
        referencePrice,
        availableMargin,
      }),
    [symbol, parsedQty, effectivePrice, type, referencePrice, availableMargin],
  )

  const blocked = disabled || feedStale || !validation.valid

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    if (blocked) return
    onRequestOrder({
      symbol,
      side,
      order_type: type,
      qty: parsedQty,
      price: type === 'LIMIT' ? effectivePrice : null,
      trigger_price: type === 'STOP_LOSS' ? effectivePrice : null,
      validity,
      reference_price: referencePrice ?? undefined,
    })
  }

  return (
    <form onSubmit={submit} className="space-y-3 overflow-y-auto p-3 text-xs">
      <div className="flex items-center justify-between">
        <h2 className="font-mono text-[10px] font-semibold uppercase tracking-widest text-[var(--text-primary)]">
          Live Order Ticket
        </h2>
        <span className="rounded border border-[color-mix(in_srgb,var(--accent-amber)_40%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)] px-1.5 py-0.5 font-mono text-[9px] text-[var(--accent-amber)]">
          STEP-UP · {precision.currency}
        </span>
      </div>

      {feedStale && (
        <div
          role="alert"
          className="rounded border border-[color-mix(in_srgb,var(--accent-crimson)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-crimson)_12%,transparent)] px-2 py-1.5 font-mono text-[10px] text-[var(--accent-crimson)]"
        >
          FEED STALE: Live manual order submission is locked until fresh quotes arrive.
        </div>
      )}

      <p className="text-[10px] leading-4 text-[var(--text-muted)]">
        Submitting opens the 2-step confirmation dialog showing notional, tax/fee estimate, and margin impact.
      </p>

      <div className="grid grid-cols-2 gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-1">
        <button
          type="button"
          aria-pressed={side === 'BUY'}
          onClick={() => setSide('BUY')}
          className={`rounded py-1.5 font-mono font-semibold ${
            side === 'BUY'
              ? 'bg-[var(--accent-emerald)] text-[var(--bg-canvas)]'
              : 'text-[var(--text-muted)]'
          }`}
        >
          BUY
        </button>
        <button
          type="button"
          aria-pressed={side === 'SELL'}
          onClick={() => setSide('SELL')}
          className={`rounded py-1.5 font-mono font-semibold ${
            side === 'SELL'
              ? 'bg-[var(--accent-crimson)] text-[var(--text-on-accent)]'
              : 'text-[var(--text-muted)]'
          }`}
        >
          SELL
        </button>
      </div>

      <label className="block font-mono text-[9px] uppercase text-[var(--text-muted)]">
        Symbol ({precision.exchangeTz} · Lot {precision.lotSize} · Tick {precision.tickSize})
        <input
          readOnly
          value={symbol}
          className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2 py-1.5 text-xs text-[var(--text-primary)]"
        />
      </label>

      <div className="grid grid-cols-2 gap-2">
        <label className="font-mono text-[9px] uppercase text-[var(--text-muted)]">
          Order
          <select
            value={type}
            onChange={(event) => setType(event.target.value as typeof type)}
            className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs text-[var(--text-primary)]"
          >
            <option value="LIMIT">Limit (Default)</option>
            <option value="MARKET">Market (MPP Collar)</option>
            <option value="STOP_LOSS">Stop</option>
          </select>
        </label>
        <label className="font-mono text-[9px] uppercase text-[var(--text-muted)]">
          Validity
          <select
            value={validity}
            onChange={(event) => setValidity(event.target.value as typeof validity)}
            className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs text-[var(--text-primary)]"
          >
            <option>DAY</option>
            <option>IOC</option>
            <option>GTC</option>
          </select>
        </label>
      </div>

      {type === 'MARKET' && (
        <div
          role="note"
          className="rounded border border-[color-mix(in_srgb,var(--accent-amber)_45%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)] px-2 py-1.5 text-[10px] leading-4 text-[var(--accent-amber)]"
        >
          MARKET orders apply an LTP-collared Market Price Protection (MPP) band under Kotak Neo 2026 rules.
        </div>
      )}

      <div className="grid grid-cols-2 gap-2">
        <label className="font-mono text-[9px] uppercase text-[var(--text-muted)]">
          Quantity
          <input
            inputMode="decimal"
            value={quantity}
            onChange={(event) => setQuantity(event.target.value)}
            className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-right font-mono text-xs tabular-nums text-[var(--text-primary)]"
          />
        </label>
        <label className="font-mono text-[9px] uppercase text-[var(--text-muted)]">
          {type === 'STOP_LOSS' ? 'Trigger' : 'Limit'} price ({precision.currency})
          <input
            inputMode="decimal"
            value={price}
            onChange={(event) => setPrice(event.target.value)}
            placeholder={referencePrice !== null ? formatPrice(referencePrice, symbol) : ''}
            disabled={type === 'MARKET'}
            className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-right font-mono text-xs tabular-nums text-[var(--text-primary)] disabled:opacity-50"
          />
        </label>
      </div>

      <div className="space-y-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 font-mono text-[10px] tabular-nums text-[var(--text-muted)]">
        <div className="flex justify-between">
          <span>Reference ({precision.currency})</span>
          <strong className={`text-[var(--text-primary)] ${feedStale ? 'opacity-50' : ''}`}>
            {formatPrice(referencePrice, symbol)}
          </strong>
        </div>
        <div className="flex justify-between">
          <span>Est. Notional</span>
          <strong className="text-[var(--text-primary)]">
            {formatCurrency(validation.estimatedNotional, precision.currency)}
          </strong>
        </div>
        <div className="flex justify-between">
          <span>Est. Fees &amp; Tax</span>
          <strong className="text-[var(--text-primary)]">
            {formatCurrency(validation.estimatedFeeTax, precision.currency)}
          </strong>
        </div>
        <div className="flex justify-between border-t border-[var(--border-subtle)] pt-1">
          <span>Margin Impact</span>
          <strong className="text-[var(--accent-blue)]">
            {formatCurrency(validation.estimatedMargin, precision.currency)}
          </strong>
        </div>
      </div>

      {validation.error && (
        <p role="alert" className="font-mono text-[10px] text-[var(--accent-crimson)]">
          {validation.error}
        </p>
      )}

      <button
        disabled={blocked}
        className="w-full rounded bg-[var(--accent-blue)] px-3 py-2 font-mono text-[11px] font-semibold text-[var(--text-on-accent)] transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50"
      >
        {feedStale ? 'Feed Stale · Orders Locked' : 'Review with Step-Up'}
      </button>
    </form>
  )
}
