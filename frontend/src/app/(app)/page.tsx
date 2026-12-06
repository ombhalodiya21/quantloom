import Link from 'next/link'
import { Activity, ArrowUpRight, BookOpenCheck, ShieldCheck } from 'lucide-react'
import { QuantLoomHeroBanner } from '@/components/brand/QuantLoomHeroBanner'
import { QuantLoomLockupPro } from '@/components/brand/QuantLoomLockupPro'
import { ThemeToggle } from '@/components/ui/ThemeToggle'

const CAPABILITIES = [
  { icon: Activity, title: 'Research with context', text: 'Live market data, a strategy editor, and walk-forward backtests share one workspace.' },
  { icon: ShieldCheck, title: 'Risk before execution', text: 'Paper controls, explicit live step-up, and an always-visible kill switch.' },
  { icon: BookOpenCheck, title: 'Review every run', text: 'Inspect fills, risk gates, equity curves, and execution events together.' },
]

export default function LandingPage() {
  return (
    <main className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <header className="mx-auto flex max-w-[1440px] items-center justify-between gap-4 px-5 py-4 sm:px-8">
        <Link href="/" aria-label="QuantLoom home"><QuantLoomLockupPro size={32} /></Link>
        <div className="flex items-center gap-3"><ThemeToggle compact /><Link href="/lab" className="inline-flex items-center gap-2 rounded-lg bg-[var(--accent-blue)] px-4 py-2 text-sm font-semibold text-[var(--text-on-accent)] hover:brightness-110">Open Lab<ArrowUpRight className="h-4 w-4" /></Link></div>
      </header>

      <div className="mx-auto grid max-w-[1440px] gap-8 px-5 pb-16 pt-8 sm:px-8 lg:grid-cols-[1.1fr_0.9fr] lg:items-center lg:gap-14 lg:py-16">
        <section className="space-y-7">
          <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-[var(--accent-emerald)]">Quant research  execution discipline</p>
          <h1 className="max-w-3xl font-display text-4xl font-semibold leading-tight tracking-tight sm:text-5xl lg:text-6xl">Build, test, and monitor strategies in one workspace.</h1>
          <p className="max-w-2xl text-base leading-7 text-[var(--text-muted)]">A focused trading workstation for multi-market research, transparent backtests, paper execution, and risk-guarded live workflows.</p>
          <div className="flex flex-wrap items-center gap-3"><Link href="/lab" className="inline-flex items-center gap-2 rounded-lg bg-[var(--accent-blue)] px-5 py-3 text-sm font-semibold text-[var(--text-on-accent)] transition hover:brightness-110">Enter the Lab<ArrowUpRight className="h-4 w-4" /></Link><a href="https://github.com/ombhalodiya21/quantloom" target="_blank" rel="noreferrer" className="rounded-lg border border-[var(--border-subtle)] px-5 py-3 text-sm font-medium text-[var(--text-primary)] hover:bg-[var(--bg-elevated)]">View source</a></div>
          <div className="flex flex-wrap gap-x-6 gap-y-2 pt-2 font-mono text-[10px] uppercase tracking-wide text-[var(--text-muted)]"><span>Binance  NSE  US equities</span><span>Python strategy IDE</span><span>Paper-first execution</span></div>
        </section>
        <section className="space-y-4">
          <QuantLoomHeroBanner subtitle="Research, risk, and execution in a single view." />
          <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-1">{CAPABILITIES.map(({ icon: Icon, title, text }) => <article key={title} className="flex gap-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4"><span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-[color-mix(in_srgb,var(--accent-blue)_12%,transparent)] text-[var(--accent-blue)]"><Icon className="h-4 w-4" /></span><div><h2 className="text-sm font-semibold">{title}</h2><p className="mt-1 text-xs leading-5 text-[var(--text-muted)]">{text}</p></div></article>)}</div>
        </section>
      </div>
      <footer className="border-t border-[var(--border-subtle)] px-5 py-4 text-center font-mono text-[10px] text-[var(--text-muted)]">Built by Om Bhalodia  <a className="hover:text-[var(--text-primary)]" href="https://github.com/ombhalodiya21/quantloom">ombhalodiya21/quantloom</a></footer>
    </main>
  )
}
