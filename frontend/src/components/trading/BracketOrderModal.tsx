'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import type { PaperAccountSnapshot, PaperOrderCreateRequest } from '@/lib/types'
import { calculateBracketRisk } from '@/lib/bracketRisk.mjs'
import { ModalShell } from '../ui/ModalShell'

type OrderMode = 'MARKET' | 'LIMIT' | 'STOP_LOSS' | 'BRACKET'

export function BracketOrderModal({ open, symbol, lastPrice, account, defaultSide = 'BUY', disabled = false, onClose, onSubmit, onPreview, onFlatten }: {
  open: boolean
  symbol: string
  lastPrice: number | null
  account: PaperAccountSnapshot | null
  defaultSide?: 'BUY' | 'SELL'
  disabled?: boolean
  onClose: () => void
  onSubmit: (payload: PaperOrderCreateRequest) => Promise<void>
  onPreview?: (entry: string | null, takeProfit: string | null, stopLoss: string | null) => void
  onFlatten?: () => void
}) {
  const openingPriceRef = useRef(lastPrice)
  if (!open) openingPriceRef.current = lastPrice
  const [side, setSide] = useState<'BUY' | 'SELL'>(defaultSide)
  const [orderMode, setOrderMode] = useState<OrderMode>('BRACKET')
  const [validity, setValidity] = useState<'DAY' | 'IOC' | 'GTC'>('DAY')
  const [entry, setEntry] = useState('')
  const [quantity, setQuantity] = useState('1')
  const [takeProfit, setTakeProfit] = useState('')
  const [stopLoss, setStopLoss] = useState('')
  const [useTakeProfit, setUseTakeProfit] = useState(true)
  const [useStopLoss, setUseStopLoss] = useState(true)
  const [useTrailing, setUseTrailing] = useState(false)
  const [trailPoints, setTrailPoints] = useState('1')
  const [useBreakeven, setUseBreakeven] = useState(false)
  const [breakevenPoints, setBreakevenPoints] = useState('1')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (open) {
      setSide(defaultSide)
      setEntry(openingPriceRef.current?.toString() ?? '')
      setError(null)
    }
  }, [defaultSide, open])

  useEffect(() => {
    onPreview?.(open && orderMode === 'BRACKET' ? entry : null, open && useTakeProfit ? takeProfit : null, open && useStopLoss ? stopLoss : null)
    return () => onPreview?.(null, null, null)
  }, [entry, onPreview, open, orderMode, stopLoss, takeProfit, useStopLoss, useTakeProfit])

  const metrics = useMemo(() => {
    try {
      return calculateBracketRisk({ side, entry, quantity, takeProfit: useTakeProfit ? takeProfit : '', stopLoss: useStopLoss ? stopLoss : '' })
    } catch {
      return null
    }
  }, [entry, quantity, side, stopLoss, takeProfit, useStopLoss, useTakeProfit])

  const currency = account?.currency === 'INR' ? 'INR ' : '$'
  const ladder = [
    ...(useTakeProfit && takeProfit ? [{ label: 'TAKE PROFIT', price: takeProfit, color: 'var(--accent-emerald)' }] : []),
    ...(entry ? [{ label: 'ENTRY', price: entry, color: 'var(--accent-blue)' }] : []),
    ...(lastPrice !== null ? [{ label: 'LAST', price: lastPrice.toString(), color: 'var(--text-muted)' }] : []),
    ...(useStopLoss && stopLoss ? [{ label: 'STOP LOSS', price: stopLoss, color: 'var(--accent-crimson)' }] : []),
  ].sort((a, b) => Number(b.price) - Number(a.price))

  const stepQuantity = (multiplier: -1 | 1) => {
    const next = Math.max(0.0001, (Number(quantity) || 0) + multiplier * Math.max((Number(quantity) || 1) * 0.1, 0.0001))
    setQuantity(next.toFixed(4).replace(/0+$/, '').replace(/\.$/, ''))
  }

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    setError(null)
    if (disabled || busy || !metrics || Number(entry) <= 0 || Number(quantity) <= 0) return
    if (orderMode === 'BRACKET' && !useTakeProfit && !useStopLoss) {
      setError('An OCO order needs a take-profit price, a stop-loss price, or both.')
      return
    }
    setBusy(true)
    try {
      await onSubmit({
        symbol,
        side,
        order_type: orderMode,
        qty: Number(quantity),
        limit_price: orderMode === 'LIMIT' || (orderMode === 'BRACKET' && entry) ? Number(entry) : null,
        stop_price: orderMode === 'STOP_LOSS' ? Number(entry) : null,
        take_profit_price: orderMode === 'BRACKET' && useTakeProfit ? Number(takeProfit) : null,
        stop_loss_price: orderMode === 'BRACKET' && useStopLoss ? Number(stopLoss) : null,
        broker_mode: account?.broker_mode,
      })
      onClose()
    } catch (submitError) {
      setError(submitError instanceof Error ? submitError.message : 'Order submission failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <ModalShell open={open} title={`Bracket OCO  ${symbol}`} onClose={onClose} footer={<div className="flex flex-wrap items-center justify-between gap-2"><div className="flex gap-2"><button type="button" onClick={onClose} className="rounded border border-[var(--border-subtle)] px-3 py-2 text-xs text-[var(--text-muted)] hover:text-[var(--text-primary)]">Cancel</button>{onFlatten && <button type="button" onClick={onFlatten} className="rounded border border-[color-mix(in_srgb,var(--accent-amber)_40%,transparent)] px-3 py-2 text-xs text-[var(--accent-amber)]">Flatten</button>}</div><button form="bracket-order-form" disabled={disabled || busy || !metrics} className="rounded bg-[var(--accent-blue)] px-4 py-2 font-mono text-xs font-semibold text-[var(--text-on-accent)] disabled:opacity-50">{busy ? 'Submitting' : `Submit ${orderMode === 'BRACKET' ? 'OCO' : orderMode}`}</button></div>}>
      <form id="bracket-order-form" onSubmit={submit} className="grid gap-4 lg:grid-cols-[1fr_0.85fr]">
        <div className="space-y-3">
          <div className="grid grid-cols-3 gap-2"><label className="font-mono text-[9px] uppercase text-[var(--text-muted)]">Type<select value={orderMode} onChange={(event) => setOrderMode(event.target.value as OrderMode)} className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-2 text-xs text-[var(--text-primary)]"><option value="BRACKET">OCO Bracket</option><option value="LIMIT">Limit</option><option value="MARKET">Market</option><option value="STOP_LOSS">Stop</option></select></label><label className="font-mono text-[9px] uppercase text-[var(--text-muted)]">Validity<select value={validity} onChange={(event) => setValidity(event.target.value as typeof validity)} className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-2 text-xs text-[var(--text-primary)]"><option>DAY</option><option>IOC</option><option>GTC</option></select></label><label className="font-mono text-[9px] uppercase text-[var(--text-muted)]">Side<select value={side} onChange={(event) => setSide(event.target.value as typeof side)} className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-2 text-xs text-[var(--text-primary)]"><option>BUY</option><option>SELL</option></select></label></div>
          <div className="grid grid-cols-[auto_1fr_auto] items-end gap-2"><label className="font-mono text-[9px] uppercase text-[var(--text-muted)]">Entry price<input inputMode="decimal" value={entry} onChange={(event) => setEntry(event.target.value)} className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-2 text-right font-mono text-xs tabular-nums text-[var(--text-primary)]" /></label><label className="font-mono text-[9px] uppercase text-[var(--text-muted)]">Quantity<input inputMode="decimal" value={quantity} onChange={(event) => setQuantity(event.target.value)} className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-2 text-right font-mono text-xs tabular-nums text-[var(--text-primary)]" /></label><div className="mb-0.5 flex gap-1"><button type="button" onClick={() => stepQuantity(-1)} className="h-8 w-8 rounded border border-[var(--border-subtle)] text-[var(--text-primary)]" aria-label="Decrease quantity"></button><button type="button" onClick={() => stepQuantity(1)} className="h-8 w-8 rounded border border-[var(--border-subtle)] text-[var(--text-primary)]" aria-label="Increase quantity">+</button></div></div>
          <div className="flex flex-wrap gap-1">{['0.01', '0.1', '1', '10'].map((preset) => <button type="button" key={preset} onClick={() => setQuantity(preset)} className="rounded border border-[var(--border-subtle)] px-2 py-1 font-mono text-[10px] text-[var(--text-muted)] hover:text-[var(--text-primary)]">{preset}</button>)}</div>
          {orderMode === 'BRACKET' && <div className="grid grid-cols-2 gap-2">
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2"><label className="flex items-center justify-between gap-2 text-[10px] font-semibold text-[var(--accent-emerald)]"><span>Take Profit</span><input type="checkbox" checked={useTakeProfit} onChange={(event) => setUseTakeProfit(event.target.checked)} aria-label="Enable take profit" /></label><input inputMode="decimal" value={takeProfit} onChange={(event) => setTakeProfit(event.target.value)} placeholder="Target price" disabled={!useTakeProfit} className="mt-2 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-right font-mono text-xs tabular-nums text-[var(--text-primary)] disabled:opacity-40" /><p className="mt-1 font-mono text-[9px] text-[var(--text-muted)]"> {metrics?.takeProfitDelta ? `${currency}${metrics.takeProfitDelta}` : ''}</p></div>
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2"><label className="flex items-center justify-between gap-2 text-[10px] font-semibold text-[var(--accent-crimson)]"><span>Stop Loss</span><input type="checkbox" checked={useStopLoss} onChange={(event) => setUseStopLoss(event.target.checked)} aria-label="Enable stop loss" /></label><input inputMode="decimal" value={stopLoss} onChange={(event) => setStopLoss(event.target.value)} placeholder="Stop price" disabled={!useStopLoss} className="mt-2 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-right font-mono text-xs tabular-nums text-[var(--text-primary)] disabled:opacity-40" /><p className="mt-1 font-mono text-[9px] text-[var(--text-muted)]"> {metrics?.stopLossDelta ? `${currency}${metrics.stopLossDelta}` : ''}</p></div>
          </div>}
          {orderMode === 'BRACKET' && <div className="grid grid-cols-2 gap-2"><label className="flex items-center gap-2 rounded border border-[var(--border-subtle)] px-2 py-2 text-[10px] text-[var(--text-muted)]"><input type="checkbox" checked={useTrailing} onChange={(event) => setUseTrailing(event.target.checked)} />Trailing stop  pts<input inputMode="decimal" value={trailPoints} onChange={(event) => setTrailPoints(event.target.value)} disabled={!useTrailing} className="w-14 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-1 py-1 text-right font-mono text-[10px] tabular-nums text-[var(--text-primary)]" /></label><label className="flex items-center gap-2 rounded border border-[var(--border-subtle)] px-2 py-2 text-[10px] text-[var(--text-muted)]"><input type="checkbox" checked={useBreakeven} onChange={(event) => setUseBreakeven(event.target.checked)} />Breakeven  pts<input inputMode="decimal" value={breakevenPoints} onChange={(event) => setBreakevenPoints(event.target.value)} disabled={!useBreakeven} className="w-14 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-1 py-1 text-right font-mono text-[10px] tabular-nums text-[var(--text-primary)]" /></label></div>}
          <p className="text-[9px] leading-4 text-[var(--text-muted)]">The current order APIs accept fixed TP/SL prices and DAY/IOC/GTC preview settings. Trailing and breakeven controls are preview-only; they are not sent as dynamic broker instructions.</p>
          {error && <p role="alert" className="rounded border border-[var(--accent-crimson)]/40 bg-[color-mix(in_srgb,var(--accent-crimson)_10%,transparent)] px-2 py-1.5 text-[10px] text-[var(--accent-crimson)]">{error}</p>}
        </div>

        <div className="space-y-3"><section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3"><div className="mb-3 flex items-center justify-between"><h3 className="font-mono text-[9px] uppercase tracking-widest text-[var(--text-muted)]">Bracket Price Ladder</h3><span className="font-mono text-[9px] text-[var(--text-muted)]">{symbol}</span></div><div className="space-y-1">{ladder.map((level, index) => <div key={`${level.label}-${index}`} className="flex items-center justify-between rounded px-2 py-1.5 font-mono text-[10px]" style={{ backgroundColor: `color-mix(in srgb, ${level.color} 9%, transparent)` }}><span style={{ color: level.color }}>{level.label}</span><strong className="tabular-nums" style={{ color: level.color }}>{Number(level.price).toLocaleString(undefined, { maximumFractionDigits: 4 })}</strong></div>)}</div></section>
          <div className="grid grid-cols-2 gap-2">{[
            ['Risk / Reward', metrics?.riskReward ?? ''],
            ['Max Risk', metrics?.riskAmount ? `${currency}${metrics.riskAmount}` : ''],
            ['Target Reward', metrics?.targetReward ? `${currency}${metrics.targetReward}` : ''],
            ['Margin  1 estimate', metrics?.notional ? `${currency}${metrics.notional}` : ''],
            ['Daily Loss Remaining', ''],
          ].map(([label, value]) => <div key={label} className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2"><p className="font-mono text-[8px] uppercase tracking-wide text-[var(--text-muted)]">{label}</p><p className="mt-1 font-mono text-xs font-semibold tabular-nums text-[var(--text-primary)]">{value}</p></div>)}</div>
          {onFlatten && <button type="button" onClick={onFlatten} className="w-full rounded border border-[color-mix(in_srgb,var(--accent-amber)_35%,transparent)] px-3 py-2 font-mono text-[10px] font-semibold text-[var(--accent-amber)]">Flatten current position</button>}
        </div>
      </form>
    </ModalShell>
  )
}
