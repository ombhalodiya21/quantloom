import Link from 'next/link'
import { ArrowRight } from 'lucide-react'

const PILLARS = [
  {
    index: '01',
    title: 'Split Chart & Strategy IDE',
    body: 'Author Python strategies alongside synchronized bar-by-bar replay, indicators, and visual rule compilation.',
  },
  {
    index: '02',
    title: 'Four-Gate Overfit Filter',
    body: 'Audit Deflated Sharpe, walk-forward windows, friction stress, and Monte Carlo drawdowns before promoting capital.',
  },
  {
    index: '03',
    title: 'Multi-Market Tax & Margin',
    body: 'Model Binance Spot maker/taker schedules alongside India equity and NFO statutory levies in exact Decimal precision.',
  },
  {
    index: '04',
    title: 'Zero-Cost Self-Hosted Core',
    body: 'Deploy the complete MIT stack on your workstation or ARM64 cloud node with encrypted BYOK broker credentials.',
  },
]

const CAPABILITY_ROWS = [
  ['Ledger & Slippage Precision', 'Exact Decimal + India STT', 'Partial', 'Manual'],
  ['Statistical Validation', 'DSR + PBO + 4-Gate WFO', 'Enterprise Tier', 'DIY'],
  ['India + Crypto Execution', 'Kotak Neo 2026 & Binance WS', 'Limited India NFO', 'Ad-hoc'],
  ['Authoring Workflow', 'Monaco IDE + Visual + Replay + CLI', 'Web Only', 'No UI'],
]

const FAQ_ITEMS = [
  [
    'Is QuantLoom free to self-host?',
    'Yes. The core engine, workstation, and CLI are open-source under the MIT License. You bring your own host, market feeds, and broker keys.',
  ],
  [
    'How are broker credentials stored?',
    'API secrets stay on your host encrypted via MultiFernet keys or in local session config, guarded by single-use step-up confirmation.',
  ],
  [
    'Does QuantLoom eliminate trading risk?',
    'No. Simulated returns depend on assumptions about fills, liquidity, and fees and do not guarantee live performance.',
  ],
  [
    'Is QuantLoom a SEBI-registered algo provider?',
    'No. QuantLoom is self-hosted trading software, not an adviser or broker. Compliance depends on your own infrastructure and broker approvals.',
  ],
]

function FlatWorkstationPreview() {
  return (
    <div className="overflow-hidden rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
      {/* Slim 36px Studio Chrome */}
      <div className="flex h-9 items-center justify-between border-b border-[var(--border-subtle)] px-4 font-mono text-[11px] text-[var(--text-muted)]">
        <div className="flex items-center gap-3">
          <span className="font-semibold text-[var(--text-primary)]">quantloom.lab</span>
          <span className="text-[var(--border-subtle)]">/</span>
          <span>BTCUSDT · 1H</span>
        </div>
        <div className="flex items-center gap-3 tabular-nums">
          <span className="text-[var(--accent-emerald)]">Sharpe 1.94</span>
          <span className="rounded border border-[var(--border-subtle)] px-1.5 py-0.5 text-[10px]">
            BACKTEST
          </span>
        </div>
      </div>

      {/* Clean 2-Pane Split Preview */}
      <div className="grid divide-y divide-[var(--border-subtle)] sm:grid-cols-2 sm:divide-x sm:divide-y-0">
        <div className="p-4">
          <div className="flex items-baseline justify-between font-mono text-[11px]">
            <span className="text-[var(--text-muted)]">EQUITY CURVE</span>
            <span className="font-semibold tabular-nums text-[var(--accent-emerald)]">
              +28.42%
            </span>
          </div>
          <div className="mt-5 flex h-28 items-end gap-1.5">
            {[24, 30, 28, 38, 44, 41, 56, 63, 59, 74, 82, 91].map((h, i) => (
              <span
                key={i}
                style={{ height: `${h}%` }}
                className="flex-1 rounded-t bg-[color-mix(in_srgb,var(--accent-blue)_65%,transparent)]"
              />
            ))}
          </div>
          <div className="mt-4 grid grid-cols-3 border-t border-[var(--border-subtle)] pt-3 font-mono text-[10px] tabular-nums">
            <div>
              <p className="text-[var(--text-muted)]">WIN RATE</p>
              <p className="mt-0.5 text-[var(--text-primary)]">61.5%</p>
            </div>
            <div>
              <p className="text-[var(--text-muted)]">MAX DD</p>
              <p className="mt-0.5 text-[var(--accent-crimson)]">-4.8%</p>
            </div>
            <div>
              <p className="text-[var(--text-muted)]">TRADES</p>
              <p className="mt-0.5 text-[var(--text-primary)]">142</p>
            </div>
          </div>
        </div>

        <div className="bg-[var(--bg-canvas)] p-4 font-mono text-[11px] leading-6 text-[var(--text-muted)]">
          <p className="text-[10px] uppercase tracking-wider">strategy.py</p>
          <pre className="mt-3 overflow-x-hidden text-[11px] leading-5 text-[var(--text-primary)]">
{`class DualEmaTrend(Strategy):
  def on_bar(self, ctx, bar):
    if fast > slow and rsi < 70:
      qty = risk_atr(ctx, bar)
      self.buy(ctx.symbol, qty,
        stop_loss=bar.close * 0.975)`}
          </pre>
        </div>
      </div>
    </div>
  )
}

export default function MarketingHomePage() {
  return (
    <div>
      {/* Hero */}
      <section className="mx-auto grid max-w-[1360px] items-center gap-12 px-6 py-20 sm:px-8 lg:grid-cols-[0.95fr_1.05fr] lg:py-28">
        <div className="space-y-6">
          <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-[var(--accent-blue)]">
            QuantLoom Workbench
          </p>
          <h1 className="max-w-xl font-display text-4xl font-semibold leading-[1.12] tracking-tight sm:text-5xl">
            Research with precision. Execute with explicit controls.
          </h1>
          <p className="max-w-lg text-sm leading-7 text-[var(--text-muted)]">
            An open-source quantitative workstation uniting synchronized chart replay, AST-sandboxed Python backtests, statistical gatekeeping, and BYOK broker execution.
          </p>
          <div className="flex flex-wrap items-center gap-3 pt-1">
            <Link
              href="/lab"
              className="inline-flex h-10 items-center gap-2 rounded-md bg-[var(--accent-brand)] px-5 text-xs font-semibold text-[var(--text-on-brand)] transition hover:bg-[var(--accent-brand-hover)]"
            >
              Launch Lab
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
            <Link
              href="/docs"
              className="inline-flex h-10 items-center rounded-md border border-[var(--border-subtle)] px-5 text-xs font-medium text-[var(--text-primary)] transition hover:border-[var(--accent-blue)]"
            >
              Read documentation
            </Link>
          </div>
        </div>

        <FlatWorkstationPreview />
      </section>

      {/* Hairline Typographic Pillars */}
      <section className="border-t border-[var(--border-subtle)] bg-[var(--bg-surface)]">
        <div className="mx-auto max-w-[1360px] px-6 py-20 sm:px-8">
          <div className="flex flex-wrap items-baseline justify-between gap-4">
            <h2 className="font-display text-2xl font-semibold tracking-tight sm:text-3xl">
              Engineered for signal clarity.
            </h2>
            <Link
              href="/compare"
              className="font-mono text-xs text-[var(--accent-blue)] hover:underline"
            >
              Compare 7 platforms →
            </Link>
          </div>

          <div className="mt-10 grid gap-8 sm:grid-cols-2 lg:grid-cols-4">
            {PILLARS.map((item) => (
              <div
                key={item.index}
                className="border-t border-[var(--border-subtle)] pt-5"
              >
                <p className="font-mono text-[11px] text-[var(--text-muted)]">{item.index}</p>
                <h3 className="mt-3 text-sm font-semibold text-[var(--text-primary)]">
                  {item.title}
                </h3>
                <p className="mt-2 text-xs leading-6 text-[var(--text-muted)]">{item.body}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Clean Comparison Matrix */}
      <section className="border-t border-[var(--border-subtle)]">
        <div className="mx-auto max-w-[1360px] px-6 py-20 sm:px-8">
          <p className="font-mono text-[11px] uppercase tracking-wider text-[var(--text-muted)]">
            Architecture Snapshot
          </p>
          <h2 className="mt-2 font-display text-2xl font-semibold tracking-tight">
            Why quant teams self-host QuantLoom
          </h2>

          <div className="mt-8 overflow-x-auto border-y border-[var(--border-subtle)]">
            <table className="w-full border-collapse text-left text-xs">
              <thead className="border-b border-[var(--border-subtle)] font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                <tr>
                  <th className="py-3.5 pr-4">Capability</th>
                  <th className="px-4 py-3.5 text-[var(--accent-blue)]">QuantLoom ($0 OSS)</th>
                  <th className="px-4 py-3.5">Hosted Clouds</th>
                  <th className="px-4 py-3.5">Local Scripts</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {CAPABILITY_ROWS.map(([cap, ql, host, raw]) => (
                  <tr key={cap}>
                    <td className="py-3.5 pr-4 font-medium text-[var(--text-primary)]">{cap}</td>
                    <td className="px-4 py-3.5 font-mono font-semibold text-[var(--accent-emerald)]">
                      {ql}
                    </td>
                    <td className="px-4 py-3.5 text-[var(--text-muted)]">{host}</td>
                    <td className="px-4 py-3.5 text-[var(--text-muted)]">{raw}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      {/* Hairline FAQ + Closing CTA */}
      <section className="border-t border-[var(--border-subtle)] bg-[var(--bg-surface)]">
        <div className="mx-auto max-w-4xl px-6 py-20 sm:px-8">
          <h2 className="font-display text-2xl font-semibold tracking-tight">
            Frequently asked questions
          </h2>
          <div className="mt-8 divide-y divide-[var(--border-subtle)] border-y border-[var(--border-subtle)]">
            {FAQ_ITEMS.map(([question, answer]) => (
              <details key={question} className="group py-4">
                <summary className="cursor-pointer list-none text-sm font-medium text-[var(--text-primary)] marker:hidden">
                  {question}
                  <span className="float-right font-mono text-[var(--accent-blue)]">+</span>
                </summary>
                <p className="mt-3 max-w-2xl text-xs leading-6 text-[var(--text-muted)]">
                  {answer}
                </p>
              </details>
            ))}
          </div>

          <div className="mt-12 flex flex-wrap items-center justify-between gap-4 border-t border-[var(--border-subtle)] pt-8">
            <div>
              <h3 className="font-display text-lg font-semibold">Start a clean strategy workspace.</h3>
              <p className="mt-1 text-xs text-[var(--text-muted)]">
                Self-hosted, transparent Decimal accounting, zero cloud lock-in.
              </p>
            </div>
            <Link
              href="/lab"
              className="inline-flex h-9 items-center gap-2 rounded-md bg-[var(--accent-blue)] px-4 text-xs font-semibold text-[var(--text-on-accent)] transition hover:brightness-110"
            >
              Open Lab
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>
      </section>
    </div>
  )
}
