'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import {
  Activity,
  ArrowRight,
  Database,
  KeyRound,
  Search,
  ShieldCheck,
} from 'lucide-react'
import { fetchDatasets, searchDatasetSymbols } from '@/lib/api'
import type { DatasetSummary, DatasetSymbolMatch } from '@/lib/types'

const CATEGORY_TABS: Array<{ id: string; label: string }> = [
  { id: 'ALL', label: 'All Feeds' },
  { id: 'SPOT_EQUITIES', label: 'Spot & Equities' },
  { id: 'FUTURES_PERPS', label: 'Futures & Perps' },
  { id: 'OPTIONS_GREEKS', label: 'Options & Greeks' },
  { id: 'FUNDAMENTALS', label: 'Fundamentals' },
  { id: 'ALTERNATIVE_SENTIMENT', label: 'Alt & Sentiment' },
]

function qualityPillStyle(badge?: string): string {
  switch (badge) {
    case 'INSTITUTIONAL A+':
      return 'bg-[color-mix(in_srgb,var(--accent-emerald)_15%,transparent)] text-[var(--accent-emerald)]'
    case 'VERIFIED':
      return 'bg-[color-mix(in_srgb,var(--accent-blue)_15%,transparent)] text-[var(--accent-blue)]'
    case 'STALE':
      return 'bg-[color-mix(in_srgb,var(--accent-crimson)_15%,transparent)] text-[var(--accent-crimson)]'
    default:
      return 'bg-[color-mix(in_srgb,var(--accent-amber)_15%,transparent)] text-[var(--accent-amber)]'
  }
}

export default function DataMarketplacePage() {
  const [datasets, setDatasets] = useState<DatasetSummary[]>([])
  const [categoryFilter, setCategoryFilter] = useState('ALL')
  const [query, setQuery] = useState('')
  const [symbolMatches, setSymbolMatches] = useState<DatasetSymbolMatch[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    void fetchDatasets()
      .then(setDatasets)
      .catch((err) => setError(err instanceof Error ? err.message : 'Unable to load datasets.'))
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    const trimmed = query.trim()
    if (!trimmed) {
      setSymbolMatches([])
      return
    }
    const timer = window.setTimeout(() => {
      void searchDatasetSymbols(trimmed)
        .then((res) => setSymbolMatches(res))
        .catch(() => setSymbolMatches([]))
    }, 180)
    return () => window.clearTimeout(timer)
  }, [query])

  const visible =
    categoryFilter === 'ALL'
      ? datasets
      : datasets.filter((d) => (d.category || d.asset_class) === categoryFilter)

  return (
    <div className="mx-auto max-w-[1440px] space-y-6 px-4 py-10 sm:px-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-emerald)]">
            QuantLoom Institutional Data Catalog
          </p>
          <h1 className="mt-1 flex items-center gap-2 text-3xl font-bold tracking-tight">
            <Database className="h-7 w-7 text-[var(--accent-blue)]" />
            Data Library & Datasets Marketplace
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-[var(--text-muted)]">
            Explore Spot Equities, Perpetual Futures &amp; Funding, NFO Options Chains &amp; Greeks,
            Fundamentals, and Macro Sentiment feeds with real-time quality audits and Apache
            Parquet exports.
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

      <section className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap gap-2">
          {CATEGORY_TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setCategoryFilter(tab.id)}
              className={`rounded-md px-3 py-1.5 font-mono text-xs transition ${
                categoryFilter === tab.id
                  ? 'bg-[var(--accent-blue)] text-white'
                  : 'border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-muted)] hover:text-[var(--text-primary)]'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="relative w-full sm:w-80">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[var(--text-muted)]" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search symbol (e.g. NIFTY, BTC, NVDA)..."
            aria-label="Search dataset symbols"
            className="w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] py-2 pl-9 pr-3 font-mono text-xs focus:border-[var(--accent-blue)] focus:outline-none"
          />
          {symbolMatches.length > 0 && (
            <div className="absolute right-0 z-20 mt-1 max-h-64 w-full overflow-y-auto rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-1.5 shadow-xl">
              {symbolMatches.map((m) => (
                <Link
                  key={`${m.dataset_id}-${m.symbol}`}
                  href={`/data/${m.dataset_id}?symbol=${encodeURIComponent(m.symbol)}`}
                  className="flex items-center justify-between rounded px-2.5 py-2 text-xs hover:bg-[var(--bg-elevated)]"
                >
                  <div>
                    <span className="font-mono font-semibold text-[var(--accent-blue)]">
                      {m.symbol}
                    </span>
                    <span className="ml-2 text-[11px] text-[var(--text-muted)]">
                      {m.dataset_name}
                    </span>
                  </div>
                  <span className="font-mono text-[10px] text-[var(--accent-emerald)]">
                    {m.asset_class}
                  </span>
                </Link>
              ))}
            </div>
          )}
        </div>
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
                  <div className="flex items-center gap-1.5">
                    {ds.quality_badge && (
                      <span
                        className={`inline-flex items-center gap-1 rounded px-2 py-0.5 tabular-nums ${qualityPillStyle(
                          ds.quality_badge,
                        )}`}
                      >
                        <Activity className="h-3 w-3" />
                        {ds.quality_badge}
                        {ds.coverage_pct != null ? ` ${ds.coverage_pct}%` : ''}
                      </span>
                    )}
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
                  Inspect &amp; Export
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
