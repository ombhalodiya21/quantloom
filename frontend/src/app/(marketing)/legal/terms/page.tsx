import type { Metadata } from 'next'

export const metadata: Metadata = {
  title: 'Terms of Service',
  description: 'QuantLoom open-source software terms of use and operator responsibilities.',
}

export default function TermsPage() {
  return (
    <article className="mx-auto max-w-3xl space-y-6 px-5 py-14 sm:px-8">
      <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-emerald)]">
        Legal
      </p>
      <h1 className="font-display text-4xl font-semibold">Terms of Service</h1>
      <p className="text-sm leading-7 text-[var(--text-muted)]">
        QuantLoom is open-source quantitative research and execution workstation software authored by
        Om Bhalodiya and provided under the MIT License. You retain complete responsibility for all
        broker credentials, trading strategies, order parameters, and regulatory compliance.
      </p>
      <section className="space-y-2">
        <h2 className="text-lg font-semibold">1. Self-Hosted &amp; BYOK Responsibility</h2>
        <p className="text-sm leading-6 text-[var(--text-muted)]">
          API keys, TOTP secrets, static IP whitelists, and trading limits are supplied solely by
          the operator (Bring-Your-Own-Key). QuantLoom does not custody funds or transmit orders on
          your behalf without explicit step-up confirmation.
        </p>
      </section>
      <section className="space-y-2">
        <h2 className="text-lg font-semibold">2. No Investment Advice or Warranty</h2>
        <p className="text-sm leading-6 text-[var(--text-muted)]">
          Software outputs, backtests, Deflated Sharpe scores, and AI Strategist candidates are
          research aids only and carry zero guarantee of future market performance.
        </p>
      </section>
    </article>
  )
}
