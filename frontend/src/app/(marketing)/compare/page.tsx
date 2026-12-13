import Link from 'next/link'

const COLUMNS = [
  'Dimension',
  'QuantLoom (MIT $0)',
  'QuantConnect',
  'TradingView',
  'NautilusTrader',
  'StrategyQuant X',
  'IBKR / TradeStation',
  'AlgoCloud / TrendSpider',
] as const

const COMPARISON_ROWS: ReadonlyArray<readonly [string, string, string, string, string, string, string, string]> = [
  [
    'Hosting & License',
    'MIT OSS; self-hostable Docker/ARM64',
    'Managed cloud + LEAN CLI',
    'Hosted SaaS',
    'OSS Python/Rust library',
    'Desktop license',
    'Broker desktop & gateway',
    'Hosted SaaS',
  ],
  [
    'Precision Accounting',
    'Pure Decimal ledger + India Apr-2026 STT',
    'Multi-asset Lean accounting',
    'Pine Script bar simulation',
    'Event-driven Rust/Python core',
    'Backtest simulator',
    'Broker account clearing',
    'Portfolio rotation sim',
  ],
  [
    'Overfit Defense',
    '4-Gate (WFO, 1.5x friction, 1000x MC, DSR/PBO)',
    'Optimization + research notebooks',
    'Strategy Tester metrics',
    'Custom validation scripts',
    'Genetic + WFO Matrix + SPP',
    'Walk-forward / EasyLanguage',
    'Pattern & rule backtests',
  ],
  [
    'India + Global Execution',
    'Binance 2026 WS v3 + Kotak Neo SEBI 2026',
    'Global brokers (limited India NFO)',
    'Broker webhook bridges',
    'Adapter SDK (DIY India)',
    'Export to MT4/MT5/MultiCharts',
    'Native US/Global order routing',
    'US broker rotation',
  ],
  [
    'Editor, Notebooks & CLI',
    'Monaco AST IDE + .ipynb + ql watch CLI',
    'Web IDE + Jupyter + LEAN CLI',
    'Pine Editor (web)',
    'Local IDE only',
    'Visual rule builder + wizard',
    'EasyLanguage / API SDK',
    'No-code blocks / scanner',
  ],
  [
    'Live Supervision & Security',
    'Crash watchdog, ±1σ/±2σ drift cone, MultiFernet + Passkeys',
    'Managed live nodes',
    'Cloud alerts & webhooks',
    'Self-operated process',
    'External execution',
    'TWS / TradeStation client',
    'Cloud scheduler',
  ],
]

export default function ComparePage() {
  return (
    <div className="mx-auto max-w-[1440px] px-6 py-12 lg:px-8 lg:py-16">
      <div className="max-w-3xl">
        <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-blue)]">
          Architecture &amp; Workflow Benchmark
        </p>
        <h1 className="mt-3 font-display text-4xl font-semibold tracking-tight">
          QuantLoom vs. Leading Systematic Platforms
        </h1>
        <p className="mt-3 text-sm leading-6 text-[var(--text-muted)]">
          An objective, architectural comparison of workflow tradeoffs across self-hosted open-source
          infrastructure, hosted quant clouds, charting terminals, and broker execution suites.
          Capabilities and pricing plans evolve; verify each provider&apos;s current documentation
          before selecting a stack.
        </p>
      </div>

      <div className="mt-8 overflow-x-auto rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
        <table className="w-full min-w-[1100px] border-collapse text-left text-xs">
          <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
            <tr>
              {COLUMNS.map((col, idx) => (
                <th
                  key={col}
                  className={`px-4 py-3.5 ${
                    idx === 1 ? 'text-[var(--accent-blue)]' : 'text-[var(--text-muted)]'
                  }`}
                >
                  {col}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border-subtle)]">
            {COMPARISON_ROWS.map((row) => (
              <tr key={row[0]} className="align-top transition hover:bg-[var(--bg-elevated)]/50">
                <td className="px-4 py-4 font-medium text-[var(--text-primary)]">{row[0]}</td>
                <td className="px-4 py-4 font-medium text-[var(--accent-emerald)]">{row[1]}</td>
                {row.slice(2).map((cell, idx) => (
                  <td key={idx} className="px-4 py-4 leading-5 text-[var(--text-muted)]">
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="mt-6 flex flex-wrap items-center justify-between gap-4 border-t border-[var(--border-subtle)] pt-5">
        <p className="max-w-3xl text-[11px] leading-5 text-[var(--text-muted)]">
          QuantConnect, TradingView, NautilusTrader, StrategyQuant X, Interactive Brokers,
          TradeStation, AlgoCloud, and TrendSpider are trademarks of their respective owners and are
          not affiliated with QuantLoom. This table compares software workflow architecture and does
          not rank or guarantee investment returns.
        </p>
        <Link
          href="/lab"
          className="rounded-md bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-[var(--text-on-accent)]"
        >
          Launch QuantLoom Lab
        </Link>
      </div>
    </div>
  )
}
