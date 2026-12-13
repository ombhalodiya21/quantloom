'use client'

import Link from 'next/link'
import { ChevronLeft, ChevronRight, Search } from 'lucide-react'
import type { LiveTick, MarketProviderName, ProviderStatus } from '@/lib/types'

interface WatchlistEntry {
  symbol: string
  name: string
  defaultPrice: number
  defaultChangePct: number
}

interface WatchlistGroup {
  market: 'Crypto' | 'US Equities' | 'India NSE' | 'Forex'
  items: WatchlistEntry[]
}

export const GLOBAL_WATCHLIST_GROUPS: WatchlistGroup[] = [
  {
    market: 'Crypto',
    items: [
      { symbol: 'BTCUSDT', name: 'Bitcoin / USDT', defaultPrice: 96420.0, defaultChangePct: 2.84 },
      { symbol: 'ETHUSDT', name: 'Ethereum / USDT', defaultPrice: 3412.5, defaultChangePct: 1.92 },
      { symbol: 'SOLUSDT', name: 'Solana / USDT', defaultPrice: 224.8, defaultChangePct: 4.15 },
    ],
  },
  {
    market: 'US Equities',
    items: [
      { symbol: 'NVDA', name: 'NVIDIA Corp.', defaultPrice: 142.85, defaultChangePct: 2.41 },
      { symbol: 'AAPL', name: 'Apple Inc.', defaultPrice: 234.12, defaultChangePct: 0.84 },
      { symbol: 'SPY', name: 'SPDR S&P 500 ETF', defaultPrice: 598.4, defaultChangePct: 0.52 },
    ],
  },
  {
    market: 'India NSE',
    items: [
      { symbol: '^NSEI', name: 'NIFTY 50 Index', defaultPrice: 24618.5, defaultChangePct: -0.34 },
      { symbol: 'RELIANCE.NS', name: 'Reliance Industries', defaultPrice: 1312.6, defaultChangePct: 1.17 },
      { symbol: 'TCS.NS', name: 'Tata Consultancy', defaultPrice: 4188.25, defaultChangePct: 0.65 },
    ],
  },
  {
    market: 'Forex',
    items: [
      { symbol: 'EUR/USD', name: 'Euro / US Dollar', defaultPrice: 1.0584, defaultChangePct: -0.12 },
      { symbol: 'GBP/USD', name: 'British Pound / USD', defaultPrice: 1.2742, defaultChangePct: 0.19 },
      { symbol: 'USD/JPY', name: 'US Dollar / Yen', defaultPrice: 150.28, defaultChangePct: 0.41 },
    ],
  },
]

export const ALL_WATCHLIST_SYMBOLS = GLOBAL_WATCHLIST_GROUPS.flatMap((group) =>
  group.items.map((item) => item.symbol),
)

export interface WatchlistSidebarProps {
  open: boolean
  onToggleOpen: () => void
  query: string
  onQueryChange: (value: string) => void
  activeSymbol: string
  onSelectSymbol: (symbol: string) => void
  ticks: Record<string, LiveTick>
  flashMap: Record<string, 'up' | 'down'>
  providers: ProviderStatus[]
  provider: MarketProviderName
  onProviderChange: (provider: MarketProviderName) => void
}

export function WatchlistSidebar({
  open,
  onToggleOpen,
  query,
  onQueryChange,
  activeSymbol,
  onSelectSymbol,
  ticks,
  flashMap,
  providers,
  provider,
  onProviderChange,
}: WatchlistSidebarProps) {
  const kotakStatus = providers.find((p) => p.provider === 'kotak_neo')
  const normalizedQuery = query.trim().toLowerCase()

  return (
    <aside
      className={`z-30 flex min-h-0 shrink-0 flex-col overflow-hidden border-r border-[var(--border-subtle)] bg-[var(--bg-surface)] transition-[width] duration-150 ${
        open ? 'w-[220px] xl:w-64' : 'w-14'
      }`}
    >
      <div className="flex items-center justify-between border-b border-[var(--ql-border)] px-2.5 py-2">
        {open && (
          <span className="font-display text-xs font-semibold uppercase tracking-wider text-[var(--ql-text)]">
            Global Watchlist
          </span>
        )}
        <button
          type="button"
          onClick={onToggleOpen}
          aria-label={open ? 'Collapse watchlist sidebar' : 'Expand watchlist sidebar'}
          className="rounded p-1 text-[var(--ql-muted)] hover:bg-[var(--ql-bg)] hover:text-[var(--ql-text)]"
        >
          {open ? <ChevronLeft className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
        </button>
      </div>

      {open && (
        <>
          <div className="border-b border-[var(--ql-border)] p-2">
            <label className="mb-1 block font-mono text-[9px] uppercase tracking-[0.14em] text-[var(--text-muted)]" htmlFor="market-provider">Venue / market feed</label>
            <select id="market-provider" value={provider} onChange={(event) => onProviderChange(event.target.value as MarketProviderName)} className="mb-2 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]">
              <option value="auto">Synthetic / Auto</option>
              <option value="binance">Binance</option>
              <option value="kotak_neo">Kotak Neo NSE / NFO</option>
              <option value="alpaca">Alpaca</option>
              <option value="finnhub">Finnhub</option>
            </select>
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--ql-muted)]" />
              <input
                type="text"
                value={query}
                onChange={(e) => onQueryChange(e.target.value)}
                placeholder="Filter global markets..."
                className="w-full rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] py-1.5 pl-8 pr-2.5 text-xs text-[var(--ql-text)] placeholder-[var(--ql-muted)] outline-none focus:border-[var(--accent-blue)]"
              />
            </div>
          </div>

          <div className="flex-1 overflow-y-auto">
            {GLOBAL_WATCHLIST_GROUPS.map((group) => {
              const items = normalizedQuery
                ? group.items.filter(
                    (i) =>
                      i.symbol.toLowerCase().includes(normalizedQuery) ||
                      i.name.toLowerCase().includes(normalizedQuery) ||
                      group.market.toLowerCase().includes(normalizedQuery),
                  )
                : group.items

              if (items.length === 0) return null

              return (
                <div key={group.market} className="border-b border-[var(--ql-border)]">
                  <div className="flex items-center justify-between bg-[var(--ql-bg)]/60 px-3 py-1.5">
                    <span className="font-display text-[10px] font-bold uppercase tracking-[0.16em] text-[var(--ql-muted)]">
                      {group.market}
                    </span>
                    {group.market === 'India NSE' && kotakStatus && !kotakStatus.configured && (
                      <Link
                        href="/settings/brokers"
                        className="rounded border border-[color-mix(in_srgb,var(--accent-amber)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_15%,transparent)] px-1.5 py-0.5 font-mono text-[9px] font-semibold text-[var(--accent-amber)] hover:bg-[color-mix(in_srgb,var(--accent-amber)_25%,transparent)]"
                      >
                        {kotakStatus.badge ?? 'Connect Kotak Neo'}
                      </Link>
                    )}
                  </div>

                  <div className="divide-y divide-[var(--ql-border)]/60">
                    {items.map((item) => {
                      const tick = ticks[item.symbol]
                      const price = tick?.price ?? item.defaultPrice
                      const changePct = tick?.change_pct ?? item.defaultChangePct
                      const positive = changePct >= 0
                      const selected = item.symbol === activeSymbol
                      const flash = flashMap[item.symbol]
                      const decimals = price < 10 ? 4 : 2

                      return (
                        <button
                          key={item.symbol}
                          type="button"
                          onClick={() => onSelectSymbol(item.symbol)}
                          className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left transition ${
                            flash === 'up'
                              ? 'ql-flash-up'
                              : flash === 'down'
                                ? 'ql-flash-down'
                                : ''
                          } ${
                            selected
                              ? 'bg-[color-mix(in_srgb,var(--accent-blue)_15%,transparent)] border-l-2 border-l-[var(--accent-blue)]'
                              : 'hover:bg-[var(--ql-bg)]/50'
                          }`}
                        >
                          <div className="min-w-0">
                            <span className="font-mono block text-xs font-semibold text-[var(--ql-text)]">
                              {item.symbol}
                            </span>
                            <span className="block truncate text-[11px] text-[var(--ql-muted)]">
                              {item.name}
                            </span>
                          </div>
                          <div className="text-right font-mono text-xs shrink-0">
                            <span className="block font-semibold text-[var(--ql-text)]">
                              {price.toLocaleString('en-US', {
                                minimumFractionDigits: decimals,
                                maximumFractionDigits: decimals,
                              })}
                            </span>
                            <span
                              className={`block text-[11px] ${
                                positive ? 'text-[var(--accent-emerald)]' : 'text-[var(--accent-crimson)]'
                              }`}
                            >
                              {positive ? '+' : ''}
                              {changePct.toFixed(2)}%
                            </span>
                          </div>
                        </button>
                      )
                    })}
                  </div>
                </div>
              )
            })}
          </div>
        </>
      )}
    </aside>
  )
}
