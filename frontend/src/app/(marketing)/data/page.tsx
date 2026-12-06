'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { ArrowRight, Database, KeyRound, ShieldCheck } from 'lucide-react'
import { fetchDatasets } from '@/lib/api'
import type { DatasetSummary } from '@/lib/types'

export default function DataMarketplacePage() {
  const [datasets, setDatasets] = useState<DatasetSummary[]>([])
  const [assetFilter, setAssetFilter] = useState('ALL')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    void fetchDatasets()
      .then(setDatasets)
      .catch((err) => setError(err instanceof Error ? err.message : 'Unable to load datasets.'))
      .finally(() => setLoading(false))
  }, [])

  const classes = ['ALL', ...Array.from(new Set(datasets.map((d) => d.asset_class)))]
  const visible =
    assetFilter === 'ALL' ? datasets : datasets.filter((d) => d.asset_class === assetFilter)

  return (
    <div className="mx-auto max-w-[1440px] space-y-6 px-4 py-10 sm:px-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-emerald)]">
            QuantLoom Data Catalog
          </p>
          <h1 className="mt-1 flex items-center gap-2 text-3xl font-bold tracking-tight">
            <Database className="h-7 w-7 text-[var(--accent-blue)]" />
            Data Library & Datasets Marketplace
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-[var(--text-muted)]">
            Explore OHLCV feeds, Kotak Neo Scrip Master schedules, and deterministic synthetic stress datasets with interactive previews and CSV/JSON exports.
          </p>
        </div>
        <Link
          href="/settings/brokers"
          className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 py-2 text-xs font-medium hover:border-[var(--accent-blue)]"
        >
          <KeyRound className="h-3.5 w-3.5" />
          Configure BYOK Keys
        </Link>
      </header>

      <section className="flex flex-wrap gap-2">
        {classes.map((cls) => (
          <button
            key={cls}
            type="button"
            onClick={() => setAssetFilter(cls)}
            className={`rounded-md px-3 py-1.5 font-mono text-xs transition ${
              assetFilter === cls
                ? 'bg-[var(--accent-blue)] text-white'
                : 'border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-muted)] hover:text-[var(--text-primary)]'
            }`}
          >
            {cls}
          </button>
        ))}
      </section>

      {error && (
        <div className="rounded-lg border border-[var(--accent-amber)] bg-[var(--bg-surface)] px-4 py-3 text-xs text-[var(--accent-amber)]">
          {error}
        </div>
      )}

      {loading ? (
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center text-sm text-[var(--text-muted)]">
          Loading dataset catalog…
        </div>
      ) : (
        <section className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
          {visible.map((ds) => (
            <article
              key={ds.id}
              className="flex flex-col justify-between rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"
            >
              <div>
                <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[10px]">
                  <span className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2 py-0.5 text-[var(--accent-blue)]">
                    {ds.asset_class}
                  </span>
                  <span
                    className={`inline-flex items-center gap-1 rounded px-2 py-0.5 ${
                      ds.provider_configured || !ds.byok_required
                        ? 'bg-[color-mix(in_srgb,var(--accent-emerald)_15%,transparent)] text-[var(--accent-emerald)]'
                        : 'bg-[color-mix(in_srgb,var(--accent-amber)_15%,transparent)] text-[var(--accent-amber)]'
                    }`}
                  >
                    <ShieldCheck className="h-3 w-3" />
                    {ds.byok_badge}
                  </span>
                </div>

                <h2 className="mt-3 text-lg font-semibold">{ds.name}</h2>
                <p className="mt-1.5 text-xs leading-relaxed text-[var(--text-muted)]">
                  {ds.description}
                </p>

                <dl className="mt-4 grid grid-cols-2 gap-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono text-[11px] tabular-nums">
                  <div>
                    <dt className="text-[10px] text-[var(--text-muted)]">Resolutions</dt>
                    <dd className="mt-0.5 font-medium">{ds.resolutions.join(', ')}</dd>
                  </div>
                  <div>
                    <dt className="text-[10px] text-[var(--text-muted)]">History Span</dt>
                    <dd className="mt-0.5 font-medium">{ds.history_span}</dd>
                  </div>
                </dl>
              </div>

              <div className="mt-4 flex items-center justify-between border-t border-[var(--border-subtle)] pt-3.5">
                <span className="font-mono text-[11px] text-[var(--text-muted)]">
                  {ds.symbols.slice(0, 3).join(' • ')}
                </span>
                <Link
                  href={`/data/${ds.id}`}
                  className="inline-flex items-center gap-1 rounded bg-[var(--accent-blue)] px-3 py-1.5 text-xs font-semibold text-white hover:opacity-90"
                >
                  Inspect & Export
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </article>
          ))}
        </section>
      )}
    </div>
  )
}
