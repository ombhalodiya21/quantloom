import fs from 'node:fs'
import path from 'node:path'
import type { Metadata } from 'next'

export const metadata: Metadata = {
  title: 'Risk Disclaimer',
  description: 'QuantLoom algorithmic trading risk, SEBI April 2026 notice, and backtest limits.',
}

function loadDisclaimerText(): string {
  const candidates = [
    path.resolve(process.cwd(), '../DISCLAIMER.md'),
    path.resolve(process.cwd(), 'DISCLAIMER.md'),
  ]
  for (const p of candidates) {
    if (fs.existsSync(p)) {
      return fs.readFileSync(p, 'utf-8')
    }
  }
  return 'QuantLoom is open-source quantitative software, not a SEBI-registered investment adviser or broker. Trading derivatives, equities, and crypto assets carries substantial risk of loss.'
}

export default function DisclaimerPage() {
  const content = loadDisclaimerText()
  return (
    <article className="mx-auto max-w-3xl space-y-6 px-5 py-14 sm:px-8">
      <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-amber)]">
        Risk &amp; Regulatory Notice
      </p>
      <h1 className="font-display text-4xl font-semibold">Algorithmic Trading Disclaimer</h1>
      <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 text-xs leading-relaxed whitespace-pre-wrap text-[var(--text-primary)]">
        {content}
      </div>
    </article>
  )
}
