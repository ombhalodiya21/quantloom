import type { OrderBookSnapshot } from '@/lib/types'

export function OrderBookDepthPanel({ orderBook, symbol }: { orderBook: OrderBookSnapshot | null; symbol: string }) {
  const levels = [...(orderBook?.asks ?? []).slice(0, 6).reverse(), ...(orderBook?.bids ?? []).slice(0, 6)]
  const maxTotal = Math.max(1, ...levels.map((level) => level.total))
  return (
    <section className="flex min-h-0 flex-col border-b border-[var(--border-subtle)] bg-[var(--bg-surface)]">
      <header className="flex items-center justify-between border-b border-[var(--border-subtle)] px-3 py-2"><h2 className="font-mono text-[10px] font-semibold uppercase tracking-widest">Depth Ladder</h2><span className="font-mono text-[9px] text-[var(--text-muted)]">{symbol}</span></header>
      <div className="grid grid-cols-[1fr_1fr_1fr] px-3 py-1 font-mono text-[9px] uppercase tracking-wide text-[var(--text-muted)]"><span>Side / Qty</span><span className="text-right">Price</span><span className="text-right">Cum.</span></div>
      <div className="max-h-44 overflow-y-auto px-2 pb-2 font-mono text-[10px] tabular-nums">
        {levels.length ? levels.map((level, index) => {
          const bid = index >= Math.min(6, orderBook?.asks.length ?? 0)
          const color = bid ? 'var(--accent-emerald)' : 'var(--accent-crimson)'
          return <div key={`${bid ? 'bid' : 'ask'}-${level.price}-${index}`} className="relative grid grid-cols-[1fr_1fr_1fr] items-center px-1 py-0.5"><span className="absolute inset-y-0 right-0 opacity-[0.12]" style={{ width: `${Math.max(2, level.total / maxTotal * 100)}%`, backgroundColor: color }} /><span className="relative text-[var(--text-muted)]">{bid ? 'B' : 'A'} {level.size.toFixed(3)}</span><strong className="relative text-right" style={{ color }}>{level.price.toFixed(2)}</strong><span className="relative text-right text-[var(--text-muted)]">{level.total.toFixed(3)}</span></div>
        }) : <p className="px-1 py-3 text-center text-[var(--text-muted)]">Waiting for order-book snapshot</p>}
      </div>
      {orderBook && <div className="border-t border-[var(--border-subtle)] px-3 py-1.5 font-mono text-[9px] text-[var(--text-muted)]">Spread <strong className="tabular-nums text-[var(--text-primary)]">{orderBook.spread.toFixed(2)}</strong></div>}
    </section>
  )
}
