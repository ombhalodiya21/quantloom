import Link from 'next/link'
import { Activity, ArrowRight, Braces, Database, ShieldCheck } from 'lucide-react'
import { QuantLoomHeroBanner } from '@/components/brand/QuantLoomHeroBanner'
import { LandingDemoWidget } from '@/components/marketing/LandingDemoWidget'

const PILLARS = [
  { icon: Braces, title: 'IDE and bracket execution', body: 'Write strategies beside market context. Review entry, target, stop, and risk before submitting an order.' },
  { icon: Activity, title: 'Four-gate validation', body: 'Inspect edge, sample size, walk-forward stability, and drawdown checks before promoting a candidate.' },
  { icon: ShieldCheck, title: 'BYOK vault and broker controls', body: 'Keep broker credentials under your control with encrypted storage, explicit confirmation, and configurable network safeguards.' },
  { icon: Database, title: '$0 self-hosted core', body: 'Run the open-source workspace on your own Docker host, including ARM64 OCI instances.' },
]

function TerminalShowcase({ mode }: { mode: 'dark' | 'light' }) {
  return <div data-preview-theme={mode} className="preview-theme rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 shadow-xl"><div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-2"><span className="font-mono text-[9px] uppercase tracking-widest text-[var(--text-muted)]">{mode} workstation</span><span className="rounded-full border border-[var(--border-subtle)] px-2 py-0.5 font-mono text-[8px] text-[var(--accent-emerald)]">PAPER</span></div><div className="grid grid-cols-[0.85fr_2fr_0.9fr] gap-2 pt-2"><div className="space-y-2"><div className="h-16 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2"><p className="font-mono text-[8px] text-[var(--text-muted)]">WATCHLIST</p><p className="mt-2 font-mono text-[9px] tabular-nums">BTCUSDT <span className="text-[var(--accent-emerald)]">+2.4%</span></p></div><div className="h-16 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2"><p className="font-mono text-[8px] text-[var(--text-muted)]">QUOTE TICKS</p><p className="mt-2 font-mono text-[9px] tabular-nums">10:42:08 · 96,420</p></div></div><div className="space-y-2"><div className="h-24 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2"><p className="font-mono text-[8px] text-[var(--text-muted)]">BTCUSDT · 1H · DEPTH / PRICE</p><div className="mt-2 flex h-12 items-end gap-1">{[34, 48, 40, 64, 52, 81, 62, 92, 73, 86, 69, 77].map((height, index) => <span key={index} style={{ height: `${height}%` }} className={`flex-1 rounded-t ${index > 6 ? 'bg-[var(--accent-emerald)]/60' : 'bg-[var(--accent-blue)]/55'}`} />)}</div></div><div className="h-14 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2 font-mono text-[8px] text-[var(--text-muted)]">STRATEGY EDITOR <span className="text-[var(--accent-blue)]">risk = stop_distance × qty</span></div></div><div className="space-y-2"><div className="h-16 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2"><p className="font-mono text-[8px] text-[var(--text-muted)]">ORDER TICKET</p><div className="mt-2 grid grid-cols-2 gap-1"><span className="rounded bg-[var(--accent-emerald)]/20 py-1 text-center font-mono text-[8px] text-[var(--accent-emerald)]">BUY</span><span className="rounded bg-[var(--accent-crimson)]/15 py-1 text-center font-mono text-[8px] text-[var(--accent-crimson)]">SELL</span></div></div><div className="h-16 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2"><p className="font-mono text-[8px] text-[var(--text-muted)]">RISK / REWARD</p><p className="mt-2 font-mono text-xs tabular-nums text-[var(--accent-emerald)]">2.00 : 1</p></div></div></div></div>
}

export default function MarketingHomePage() {
  return <div>
    <section className="mx-auto grid max-w-[1440px] items-center gap-12 px-5 py-14 sm:px-8 lg:grid-cols-[0.9fr_1.1fr] lg:py-24">
      <div className="space-y-6"><p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-emerald)]">Independent quantitative workspace</p><h1 className="max-w-2xl font-display text-4xl font-semibold leading-tight tracking-tight sm:text-5xl lg:text-6xl">Research with discipline. Execute with clear controls.</h1><p className="max-w-xl text-sm leading-7 text-[var(--text-muted)]">A self-hostable strategy IDE for multi-market data, zero-lookahead backtests, risk review, and broker-connected execution.</p><ul className="space-y-2 font-mono text-[10px] text-[var(--text-muted)]"><li>Zero-lookahead backtesting with Decimal ledger math</li><li>Four-gate AI validation with a human review step</li><li>Binance WebSocket and Kotak Neo broker integrations</li></ul><p className="text-[10px] leading-5 text-[var(--text-muted)]">Broker availability, approval, and regulatory requirements depend on your setup. QuantLoom is not SEBI-approved investment advice or a guarantee of broker compliance.</p><div className="flex flex-wrap gap-3"><Link href="/lab" className="inline-flex items-center gap-2 rounded-md bg-[var(--accent-blue)] px-5 py-3 text-sm font-semibold text-[var(--text-on-accent)]">Launch Lab<ArrowRight className="h-4 w-4" /></Link><Link href="/pricing" className="rounded-md border border-[var(--border-subtle)] px-5 py-3 text-sm font-medium hover:bg-[var(--bg-elevated)]">Explore pricing</Link></div></div>
      <div className="relative mx-auto w-full max-w-2xl py-8"><div className="absolute left-0 top-0 z-10 w-[76%] -rotate-6"><TerminalShowcase mode="light" /></div><div className="relative ml-auto mt-20 w-[79%] rotate-3"><TerminalShowcase mode="dark" /></div><div className="absolute -bottom-2 left-[18%] w-[64%]"><QuantLoomHeroBanner subtitle="One workspace from idea to reviewed execution." /></div></div>
    </section>
    <section className="border-y border-[var(--border-subtle)] bg-[var(--bg-surface)]"><div className="mx-auto max-w-[1440px] px-5 py-16 sm:px-8"><p className="font-mono text-[10px] uppercase tracking-widest text-[var(--accent-blue)]">Built around the work</p><h2 className="mt-3 max-w-2xl font-display text-3xl font-semibold">Research, review, and operate from one place.</h2><div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{PILLARS.map(({ icon: Icon, title, body }, index) => <article key={title} className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-5"><span className="grid h-10 w-10 place-items-center rounded-lg bg-[color-mix(in_srgb,var(--accent-blue)_12%,transparent)] text-[var(--accent-blue)]"><Icon className="h-5 w-5" /></span><p className="mt-5 font-mono text-[9px] text-[var(--text-muted)]">0{index + 1}</p><h3 className="mt-1 text-sm font-semibold">{title}</h3><p className="mt-2 text-xs leading-5 text-[var(--text-muted)]">{body}</p></article>)}</div></div></section>
    <LandingDemoWidget />
    <section className="mx-auto max-w-[1440px] px-5 pb-8 sm:px-8">
      <div className="overflow-x-auto rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6">
        <p className="font-mono text-[10px] uppercase tracking-widest text-[var(--accent-blue)]">
          Platform comparison
        </p>
        <h2 className="mt-2 font-display text-2xl font-semibold">
          Why quant engineers self-host QuantLoom
        </h2>
        <table className="mt-4 w-full border-collapse text-left text-xs">
          <thead className="border-b border-[var(--border-subtle)] font-mono text-[10px] uppercase text-[var(--text-muted)]">
            <tr>
              <th className="py-2 pr-4">Capability</th>
              <th className="px-4 py-2 text-[var(--accent-blue)]">QuantLoom ($0 OSS)</th>
              <th className="px-4 py-2">Hosted Quant Clouds</th>
              <th className="px-4 py-2">Raw Local Scripts</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border-subtle)]">
            {[
              ['Zero-lookahead Decimal ledger + India STT', 'Built-in', 'Partial', 'Manual'],
              ['Deflated Sharpe Ratio (DSR) + PBO + WFO', '4-Gate Native', 'Enterprise tier', 'DIY'],
              ['Binance WS API v3 & Kotak Neo SEBI 2026', 'BYOK Encrypted', 'Limited India NFO', 'Uncoordinated'],
              ['Interactive IDE + Notebooks + CLI Sync', 'Full Stack', 'Web Only', 'No Web Telemetry'],
            ].map(([cap, ql, host, raw]) => (
              <tr key={cap}>
                <td className="py-2.5 pr-4 font-medium">{cap}</td>
                <td className="px-4 py-2.5 font-mono font-semibold text-[var(--accent-emerald)]">{ql}</td>
                <td className="px-4 py-2.5 text-[var(--text-muted)]">{host}</td>
                <td className="px-4 py-2.5 text-[var(--text-muted)]">{raw}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
    <section className="mx-auto max-w-4xl px-5 py-16 sm:px-8"><p className="font-mono text-[10px] uppercase tracking-widest text-[var(--accent-emerald)]">Questions, plainly answered</p><h2 className="mt-3 font-display text-3xl font-semibold">Before you start</h2><div className="mt-6 divide-y divide-[var(--border-subtle)] border-y border-[var(--border-subtle)]">{[
      ['Is QuantLoom free to self-host?', 'The core repository is open source under the MIT License. You provide and operate your own hosting, data access, and broker accounts.'],
      ['Does QuantLoom manage my broker keys?', 'Broker credentials can be stored in the encrypted vault or held in your own browser configuration. QuantLoom does not sell market access.'],
      ['Does backtest performance predict future returns?', 'No. Backtests are simulations with assumptions and can differ from live results. Review the methodology, costs, data quality, and risks yourself.'],
      ['Is the software a SEBI-approved algo provider?', 'No. The project is software, not a broker or investment adviser, and does not claim SEBI approval. Users and brokers must determine which rules apply to their arrangement.'],
    ].map(([question, answer]) => <details key={question} className="group py-4"><summary className="cursor-pointer list-none text-sm font-medium marker:hidden">{question}<span className="float-right text-[var(--accent-blue)] group-open:rotate-45">+</span></summary><p className="mt-3 max-w-3xl text-xs leading-6 text-[var(--text-muted)]">{answer}</p></details>)}</div><div className="mt-12 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-7 sm:flex sm:items-center sm:justify-between"><div><h2 className="font-display text-xl font-semibold">Make the next decision with context.</h2><p className="mt-2 text-xs text-[var(--text-muted)]">Run it locally and keep your workflow under your control.</p></div><Link href="/lab" className="mt-5 inline-flex items-center gap-2 rounded-md bg-[var(--accent-blue)] px-4 py-2.5 text-xs font-semibold text-[var(--text-on-accent)] sm:mt-0">Open QuantLoom Lab<ArrowRight className="h-4 w-4" /></Link></div></section>
  </div>
}
