'use client'

import { useState } from 'react'
import type { LiveOrderCreateRequest } from '@/lib/types'

export function LiveOrderTicket({ symbol, referencePrice, disabled, onRequestOrder }: {
  symbol: string
  referencePrice: number | null
  disabled: boolean
  onRequestOrder: (order: LiveOrderCreateRequest) => void
}) {
  const [side, setSide] = useState<'BUY' | 'SELL'>('BUY')
  const [type, setType] = useState<'MARKET' | 'LIMIT' | 'STOP_LOSS'>('LIMIT')
  const [quantity, setQuantity] = useState('0.01')
  const [price, setPrice] = useState('')
  const [validity, setValidity] = useState<'DAY' | 'IOC' | 'GTC'>('DAY')
  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    const qty = Number(quantity)
    if (!Number.isFinite(qty) || qty <= 0) return
    onRequestOrder({ symbol, side, order_type: type, qty, price: type === 'LIMIT' ? Number(price || referencePrice || 0) : null, trigger_price: type === 'STOP_LOSS' ? Number(price || referencePrice || 0) : null, validity, reference_price: referencePrice ?? undefined })
  }
  return (
    <form onSubmit={submit} className="space-y-3 overflow-y-auto p-3 text-xs">
      <div className="flex items-center justify-between"><h2 className="font-mono text-[10px] font-semibold uppercase tracking-widest">Live Order Ticket</h2><span className="rounded border border-[color-mix(in_srgb,var(--accent-amber)_40%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)] px-1.5 py-0.5 font-mono text-[9px] text-[var(--accent-amber)]">STEP-UP</span></div>
      <p className="text-[10px] leading-4 text-[var(--text-muted)]">Submitting always opens the existing single-use confirmation flow. No order is sent before you confirm.</p>
      <div className="grid grid-cols-2 gap-1 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-1"><button type="button" aria-pressed={side === 'BUY'} onClick={() => setSide('BUY')} className={`rounded py-1.5 font-mono font-semibold ${side === 'BUY' ? 'bg-[var(--accent-emerald)] text-[var(--bg-canvas)]' : 'text-[var(--text-muted)]'}`}>BUY</button><button type="button" aria-pressed={side === 'SELL'} onClick={() => setSide('SELL')} className={`rounded py-1.5 font-mono font-semibold ${side === 'SELL' ? 'bg-[var(--accent-crimson)] text-[var(--text-on-accent)]' : 'text-[var(--text-muted)]'}`}>SELL</button></div>
      <label className="block font-mono text-[9px] uppercase text-[var(--text-muted)]">Symbol<input readOnly value={symbol} className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2 py-1.5 text-xs text-[var(--text-primary)]" /></label>
      <div className="grid grid-cols-2 gap-2"><label className="font-mono text-[9px] uppercase text-[var(--text-muted)]">Order<select value={type} onChange={(event) => setType(event.target.value as typeof type)} className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs text-[var(--text-primary)]"><option value="LIMIT">Limit (Default)</option><option value="MARKET">Market (MPP Collar)</option><option value="STOP_LOSS">Stop</option></select></label><label className="font-mono text-[9px] uppercase text-[var(--text-muted)]">Validity<select value={validity} onChange={(event) => setValidity(event.target.value as typeof validity)} className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs text-[var(--text-primary)]"><option>DAY</option><option>IOC</option><option>GTC</option></select></label></div>
      {type === 'MARKET' && (
        <div role="note" className="rounded border border-[color-mix(in_srgb,var(--accent-amber)_45%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)] px-2 py-1.5 text-[10px] leading-4 text-[var(--accent-amber)]">
          MARKET orders apply an LTP-collared Market Price Protection (MPP) limit band under Kotak Neo 2026 rules. Prefer LIMIT orders for tighter fill control.
        </div>
      )}
      <div className="grid grid-cols-2 gap-2"><label className="font-mono text-[9px] uppercase text-[var(--text-muted)]">Quantity<input inputMode="decimal" value={quantity} onChange={(event) => setQuantity(event.target.value)} className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-right font-mono text-xs tabular-nums text-[var(--text-primary)]" /></label><label className="font-mono text-[9px] uppercase text-[var(--text-muted)]">{type === 'STOP_LOSS' ? 'Trigger' : 'Limit'} price<input inputMode="decimal" value={price} onChange={(event) => setPrice(event.target.value)} placeholder={referencePrice?.toFixed(2) ?? ''} disabled={type === 'MARKET'} className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-right font-mono text-xs tabular-nums text-[var(--text-primary)] disabled:opacity-50" /></label></div>
      <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2 font-mono text-[10px] text-[var(--text-muted)]">Reference <strong className="tabular-nums text-[var(--text-primary)]">{referencePrice?.toLocaleString(undefined, { maximumFractionDigits: 4 }) ?? ''}</strong>  1 estimated notional <strong className="tabular-nums text-[var(--text-primary)]">{referencePrice === null ? '' : (referencePrice * (Number(quantity) || 0)).toLocaleString(undefined, { maximumFractionDigits: 2 })}</strong></div>
      <button disabled={disabled} className="w-full rounded bg-[var(--accent-blue)] px-3 py-2 font-mono text-[11px] font-semibold text-[var(--text-on-accent)] disabled:cursor-not-allowed disabled:opacity-50">Review with Step-Up</button>
    </form>
  )
}
