import type { LiveTick } from '@/lib/types'

export interface TapeTick {
  tick: LiveTick
  direction: 'up' | 'down' | 'flat'
}

export function TimesAndTradesTape({ items }: { items: TapeTick[] }) {
  return (
    <section className="flex min-h-32 flex-col border-t border-[var(--border-subtle)] bg-[var(--bg-surface)]">
      <header className="flex items-center justify-between border-b border-[var(--border-subtle)] px-3 py-2"><h2 className="font-mono text-[10px] font-semibold uppercase tracking-widest">Times &amp; Trades</h2><span className="font-mono text-[9px] text-[var(--text-muted)]">QUOTE TICKS</span></header>
      <div className="min-h-0 flex-1 overflow-y-auto px-2 py-1 font-mono text-[10px] tabular-nums">
        {items.length ? items.map(({ tick, direction }, index) => <div key={`${tick.symbol}-${tick.timestamp}-${index}`} className="grid grid-cols-[58px_1fr_auto_auto] gap-2 py-1"><time className="text-[var(--text-muted)]">{new Date(tick.timestamp * 1000).toLocaleTimeString('en-GB', { timeZone: 'Asia/Kolkata', hour12: false })}</time><span className="truncate text-[var(--text-primary)]">{tick.symbol}</span><strong className={direction === 'up' ? 'text-[var(--accent-emerald)]' : direction === 'down' ? 'text-[var(--accent-crimson)]' : 'text-[var(--text-muted)]'}>{tick.price.toLocaleString(undefined, { maximumFractionDigits: 4 })}</strong><span className="text-[var(--text-muted)]">{tick.source}</span></div>) : <p className="px-2 py-4 text-center text-[var(--text-muted)]">Waiting for market ticks</p>}
      </div>
    </section>
  )
}
