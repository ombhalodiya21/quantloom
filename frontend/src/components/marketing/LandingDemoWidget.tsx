'use client'

import Link from 'next/link'
import { useState } from 'react'
import { ArrowRight, CheckCircle2 } from 'lucide-react'

interface DemoPreset {
  id: string
  label: string
  market: string
  symbol: string
  sharpe: string
  dsr: string
  cagr: string
  maxDd: string
  trades: number
  curve: number[]
  code: string
}

const DEMO_PRESETS: DemoPreset[] = [
  {
    id: 'btc-ema',
    label: 'BTCUSDT 1h EMA Cross',
    market: 'CRYPTO',
    symbol: 'BTCUSDT',
    sharpe: '1.62',
    dsr: '0.94',
    cagr: '+24.4%',
    maxDd: '-8.2%',
    trades: 64,
    curve: [100, 101.6, 100.9, 104.2, 106.8, 105.9, 110.4, 114.8, 118.2, 121.6, 124.4],
    code: `class CryptoEmaCross(Strategy):\n    def on_bar(self, ctx, bar):\n        fast = ema(ctx.history[-12:])\n        slow = ema(ctx.history[-26:])\n        if fast > slow and ctx.positions.get(ctx.symbol, 0) <= 0:\n            self.buy(ctx.symbol, round((ctx.cash * 0.85) / bar.close, 4))`,
  },
  {
    id: 'nifty-mr',
    label: 'NIFTY50 15m Z-Score Reversion',
    market: 'INDIA_NSE_NFO',
    symbol: '^NSEI',
    sharpe: '1.44',
    dsr: '0.91',
    cagr: '+19.1%',
    maxDd: '-6.5%',
    trades: 48,
    curve: [100, 100.8, 102.3, 101.9, 104.5, 107.1, 109.6, 112.2, 115.0, 117.4, 119.1],
    code: `class NseMeanRev(Strategy):\n    def on_bar(self, ctx, bar):\n        z = zscore([b.close for b in ctx.history[-20:]])\n        if z <= -1.75 and ctx.positions.get(ctx.symbol, 0) <= 0:\n            self.buy(ctx.symbol, 50)  # Multiplied by Decimal India STT model`,
  },
  {
    id: 'aapl-mom',
    label: 'AAPL 1d Dual Momentum',
    market: 'US_EQUITIES',
    symbol: 'AAPL',
    sharpe: '1.49',
    dsr: '0.89',
    cagr: '+16.8%',
    maxDd: '-5.4%',
    trades: 42,
    curve: [100, 101.1, 102.0, 103.5, 104.8, 106.9, 109.2, 111.5, 113.8, 115.2, 116.8],
    code: `class UsDualMomentum(Strategy):\n    def on_bar(self, ctx, bar):\n        ret20 = (bar.close / ctx.history[-20].close) - 1.0\n        if ret20 > 0.03 and ctx.positions.get(ctx.symbol, 0) <= 0:\n            self.buy(ctx.symbol, int((ctx.cash * 0.80) / bar.close))`,
  },
]

export function LandingDemoWidget() {
  const [selectedId, setSelectedId] = useState(DEMO_PRESETS[0].id)
  const active = DEMO_PRESETS.find((p) => p.id === selectedId) || DEMO_PRESETS[0]

  const min = Math.min(...active.curve)
  const max = Math.max(...active.curve)
  const span = Math.max(max - min, 0.1)
  const pathD = active.curve
    .map((pt, i) => {
      const x = (i / (active.curve.length - 1)) * 520
      const y = 135 - ((pt - min) / span) * 115
      return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`
    })
    .join(' ')

  return (
    <section className="mx-auto max-w-[1440px] px-5 py-14 sm:px-8">
      <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 shadow-sm">
        <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[var(--border-subtle)] pb-4">
          <div>
            <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-blue)]">
              Interactive Tear-Sheet Preview (Read-Only Demo)
            </p>
            <h2 className="mt-1 font-display text-2xl font-semibold">
              Inspect deterministic backtests before signing in
            </h2>
          </div>
          <div className="flex flex-wrap gap-2">
            {DEMO_PRESETS.map((preset) => (
              <button
                key={preset.id}
                type="button"
                onClick={() => setSelectedId(preset.id)}
                className={`rounded-md px-3 py-1.5 font-mono text-xs transition ${
                  active.id === preset.id
                    ? 'bg-[var(--accent-blue)] text-white'
                    : 'border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                {preset.label}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-6 grid gap-6 lg:grid-cols-12">
          <div className="space-y-4 lg:col-span-7">
            <div className="grid grid-cols-2 gap-3 font-mono tabular-nums sm:grid-cols-5">
              <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
                <span className="block text-[10px] text-[var(--text-muted)]">Sharpe</span>
                <span className="mt-1 block text-base font-bold">{active.sharpe}</span>
              </div>
              <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
                <span className="block text-[10px] text-[var(--text-muted)]">DSR</span>
                <span className="mt-1 block text-base font-bold text-[var(--accent-blue)]">
                  {active.dsr}
                </span>
              </div>
              <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
                <span className="block text-[10px] text-[var(--text-muted)]">CAGR</span>
                <span className="mt-1 block text-base font-bold text-[var(--accent-emerald)]">
                  {active.cagr}
                </span>
              </div>
              <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
                <span className="block text-[10px] text-[var(--text-muted)]">Max DD</span>
                <span className="mt-1 block text-base font-bold text-[var(--accent-crimson)]">
                  {active.maxDd}
                </span>
              </div>
              <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
                <span className="block text-[10px] text-[var(--text-muted)]">4-Gate</span>
                <span className="mt-1 inline-flex items-center gap-1 text-xs font-semibold text-[var(--accent-emerald)]">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  PAPER-READY ({active.trades})
                </span>
              </div>
            </div>

            <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4">
              <div className="mb-2 flex items-center justify-between font-mono text-[10px] text-[var(--text-muted)]">
                <span>
                  {active.market} • {active.symbol} • Normalized Equity (Base 100)
                </span>
                <span className="tabular-nums text-[var(--accent-emerald)]">
                  t → t+1 Fill Model
                </span>
              </div>
              <svg viewBox="0 0 520 150" className="h-36 w-full" aria-label="Sample equity curve">
                <path
                  d={pathD}
                  fill="none"
                  stroke="var(--accent-emerald)"
                  strokeWidth="2.5"
                />
              </svg>
            </div>
          </div>

          <div className="flex flex-col justify-between space-y-4 lg:col-span-5">
            <div className="overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)]">
              <div className="border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3.5 py-2 font-mono text-[10px] text-[var(--text-muted)]">
                strategy.py · AST-Validated Preview
              </div>
              <pre className="overflow-x-auto p-3.5 font-mono text-[11px] leading-relaxed">
                <code>{active.code}</code>
              </pre>
            </div>

            <div className="flex flex-wrap gap-2">
              <Link
                href="/samples"
                className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-md bg-[var(--accent-blue)] px-4 py-2.5 text-xs font-semibold text-white hover:opacity-90"
              >
                Explore All 21 Samples
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
              <Link
                href="/strategies"
                className="inline-flex items-center justify-center rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-4 py-2.5 text-xs font-medium hover:border-[var(--accent-blue)]"
              >
                DSR Leaderboard
              </Link>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}
