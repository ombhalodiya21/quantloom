'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { Activity, ArrowRight } from 'lucide-react'
import { TopNav } from '@/components/TopNav'
import { RiskLedPill } from '@/components/ui/RiskLedPill'
import { fetchLiveDeployments } from '@/lib/api'
import type { LiveDeploymentSummary } from '@/lib/types'

export default function LiveDeploymentsIndexPage() {
  const [items, setItems] = useState<LiveDeploymentSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    void fetchLiveDeployments()
      .then(setItems)
      .catch((err) => setError(err instanceof Error ? err.message : 'Unable to load deployments.'))
      .finally(() => setLoading(false))
  }, [])

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <TopNav activeWorkspaceSection="live" environment="live" />

      <main className="mx-auto max-w-[1440px] space-y-6 px-4 py-7 sm:px-8">
        <header className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-emerald)]">
              Prop-Desk Operations
            </p>
            <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold">
              <Activity className="h-6 w-6 text-[var(--accent-blue)]" />
              Live &amp; Paper Execution Suite
            </h1>
            <p className="mt-1 text-sm text-[var(--text-muted)]">
              Inspect active equity vs baseline curves, live order blotters, portfolio margin utilization, and SEBI/Binance guardrails.
            </p>
          </div>
          <Link
            href="/lab"
            className="rounded-md bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-white"
          >
            Deploy from Lab
          </Link>
        </header>

        {error && (
          <div className="rounded-lg border border-[var(--accent-amber)] bg-[var(--bg-surface)] px-4 py-3 text-xs text-[var(--accent-amber)]">
            {error}
          </div>
        )}

        {loading ? (
          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center text-sm text-[var(--text-muted)]">
            Loading live &amp; paper deployments…
          </div>
        ) : items.length === 0 ? (
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center">
            <p className="text-sm text-[var(--text-muted)]">
              No active LIVE or PAPER deployments yet. Deploy any verified strategy from the Strategy Lab or LoomAgent to monitor it here.
            </p>
            <Link
              href="/lab"
              className="mt-4 inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-white"
            >
              Open Strategy Lab
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        ) : (
          <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {items.map((dep) => (
              <article
                key={dep.deployment_id}
                className="flex flex-col justify-between rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`rounded px-2 py-0.5 font-mono text-[10px] font-semibold ${
                        dep.mode === 'LIVE'
                          ? 'bg-[color-mix(in_srgb,var(--accent-amber)_16%,transparent)] text-[var(--accent-amber)]'
                          : 'bg-[color-mix(in_srgb,var(--accent-cyan)_16%,transparent)] text-[var(--accent-cyan)]'
                      }`}
                    >
                      {dep.mode} • {dep.broker_id}
                    </span>
                    <RiskLedPill level={dep.risk_level} label={`Risk: ${dep.risk_level}`} />
                  </div>
                  <h2 className="mt-3 text-lg font-semibold">
                    {dep.symbol}{' '}
                    <span className="font-mono text-xs text-[var(--text-muted)]">
                      ({dep.timeframe})
                    </span>
                  </h2>
                  <p className="mt-1 font-mono text-[11px] tabular-nums text-[var(--text-muted)]">
                    Run {dep.deployment_id} • {dep.status}
                  </p>
                </div>

                <div className="mt-4 flex items-center justify-between border-t border-[var(--border-subtle)] pt-3.5">
                  <span className="font-mono text-[10px] tabular-nums text-[var(--text-muted)]">
                    {new Date(dep.created_at).toLocaleString()}
                  </span>
                  <Link
                    href={`/live/${dep.deployment_id}`}
                    className="inline-flex items-center gap-1 rounded bg-[var(--accent-blue)] px-3 py-1.5 text-xs font-semibold text-white"
                  >
                    Open Desk Suite
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </div>
              </article>
            ))}
          </section>
        )}
      </main>
    </div>
  )
}
