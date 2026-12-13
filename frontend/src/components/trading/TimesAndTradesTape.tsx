import { formatPrice, formatTimestampTz, getAssetPrecision } from '@/lib/formatters'
import type { LiveTick } from '@/lib/types'

export interface TapeTick {
  tick: LiveTick
  direction: 'up' | 'down' | 'flat'
}

export function TimesAndTradesTape({
  items,
  stale = false,
}: {
  items: TapeTick[]
  stale?: boolean
}) {
  const firstSym = items[0]?.tick.symbol ?? ''
  const tz = firstSym ? getAssetPrecision(firstSym).exchangeTz : 'IST'
  return (
    <section className="flex min-h-32 flex-col border-t border-[var(--border-subtle)] bg-[var(--bg-surface)]">
      <header className="flex items-center justify-between border-b border-[var(--border-subtle)] px-3 py-2">
        <h2 className="font-mono text-[10px] font-semibold uppercase tracking-widest">
          Times &amp; Trades
        </h2>
        <span className="font-mono text-[9px] text-[var(--text-muted)]">TICKS · {tz}</span>
      </header>
      <div
        className={`min-h-0 flex-1 overflow-y-auto px-2 py-1 font-mono text-[10px] tabular-nums transition-opacity ${
          stale ? 'opacity-50' : ''
        }`}
      >
        {items.length ? (
          items.map(({ tick, direction }, index) => {
            const symTz = getAssetPrecision(tick.symbol).exchangeTz
            const arrow = direction === 'up' ? '▲' : direction === 'down' ? '▼' : '•'
            return (
              <div
                key={`${tick.symbol}-${tick.timestamp}-${index}`}
                className="grid h-8 grid-cols-[76px_1fr_auto_auto] items-center gap-2 border-b border-[var(--border-subtle)]/40 last:border-b-0"
              >
                <time className="text-[var(--text-muted)]">
                  {formatTimestampTz(tick.timestamp, symTz)}
                </time>
                <span className="truncate text-[var(--text-primary)]">{tick.symbol}</span>
                <strong
                  className={
                    direction === 'up'
                      ? 'text-[var(--accent-emerald)]'
                      : direction === 'down'
                        ? 'text-[var(--accent-crimson)]'
                        : 'text-[var(--text-muted)]'
                  }
                >
                  {arrow} {formatPrice(tick.price, tick.symbol)}
                </strong>
                <span className="text-[var(--text-muted)]">{tick.source}</span>
              </div>
            )
          })
        ) : (
          <p className="px-2 py-4 text-center text-[var(--text-muted)]">
            Waiting for market ticks
          </p>
        )}
      </div>
    </section>
  )
}
