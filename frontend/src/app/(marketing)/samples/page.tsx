'use client'

import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import { Check, Code2, Copy, Eye, Rocket, Search, X } from 'lucide-react'
import { cloneSampleToProject, fetchSamples } from '@/lib/api'
import type { ProjectMarketPreset, SampleAlgorithm } from '@/lib/types'

const MARKET_FILTERS: Array<{ id: 'ALL' | ProjectMarketPreset; label: string }> = [
  { id: 'ALL', label: 'All Markets (21)' },
  { id: 'CRYPTO', label: 'Binance Crypto' },
  { id: 'INDIA_NSE_NFO', label: 'Kotak Neo India NSE/NFO' },
  { id: 'US_EQUITIES', label: 'US Equities' },
]

export default function SamplesLibraryPage() {
  const [samples, setSamples] = useState<SampleAlgorithm[]>([])
  const [market, setMarket] = useState<'ALL' | ProjectMarketPreset>('ALL')
  const [search, setSearch] = useState('')
  const [previewSample, setPreviewSample] = useState<SampleAlgorithm | null>(null)
  const [copiedSlug, setCopiedSlug] = useState<string | null>(null)
  const [cloningSlug, setCloningSlug] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const loadSamples = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const rows = await fetchSamples({
        market: market === 'ALL' ? undefined : market,
        search: search.trim() || undefined,
      })
      setSamples(rows)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load sample algorithms.')
    } finally {
      setLoading(false)
    }
  }, [market, search])

  useEffect(() => {
    void loadSamples()
  }, [loadSamples])

  async function handleClone(slug: string) {
    setCloningSlug(slug)
    setError(null)
    try {
      const res = await cloneSampleToProject(slug)
      window.location.assign(`/lab/${res.project_id}`)
    } catch (err) {
      setError(
        err instanceof Error
          ? `${err.message} (Sign in at /login to clone into your workspace.)`
          : 'Clone failed.',
      )
      setCloningSlug(null)
    }
  }

  async function handleCopyCode(sample: SampleAlgorithm) {
    try {
      await navigator.clipboard.writeText(sample.code)
      setCopiedSlug(sample.slug)
      window.setTimeout(() => setCopiedSlug(null), 1800)
    } catch {
      // Ignore clipboard failure
    }
  }

  return (
    <div className="mx-auto max-w-[1440px] space-y-6 px-4 py-10 sm:px-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-emerald)]">
            Clean-Room Reference Strategies
          </p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">Verified Sample Algorithms</h1>
          <p className="mt-1 max-w-2xl text-sm text-[var(--text-muted)]">
            21 AST-validated, zero-lookahead Python strategies spanning Binance Crypto, Kotak Neo India NSE/F&O, and US Equities. Clone any strategy straight into your Strategy Lab.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link
            href="/docs/strategy-api"
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 py-2 text-xs font-medium hover:border-[var(--accent-blue)]"
          >
            Strategy SDK Docs
          </Link>
          <Link
            href="/learn"
            className="rounded-md bg-[var(--accent-blue)] px-3.5 py-2 text-xs font-semibold text-white"
          >
            Learning Hub
          </Link>
        </div>
      </header>

      <section className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
        <div className="flex flex-wrap gap-1.5">
          {MARKET_FILTERS.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setMarket(item.id)}
              className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                market === item.id
                  ? 'bg-[var(--accent-blue)] text-[var(--text-on-accent)]'
                  : 'border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)] hover:text-[var(--text-primary)]'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        <label className="relative min-w-60">
          <Search className="pointer-events-none absolute left-3 top-2 h-3.5 w-3.5 text-[var(--text-muted)]" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by strategy, symbol, or factor..."
            className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] py-1.5 pl-8 pr-3 text-xs focus:border-[var(--accent-blue)] focus:outline-none"
          />
        </label>
      </section>

      {error && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--accent-amber)] bg-[var(--bg-surface)] px-4 py-3 text-xs text-[var(--accent-amber)]">
          <span>{error}</span>
          <Link href="/login" className="font-semibold underline">
            Sign in →
          </Link>
        </div>
      )}

      {loading ? (
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center text-sm text-[var(--text-muted)]">
          Loading verified strategy catalog…
        </div>
      ) : (
        <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {samples.map((sample) => (
            <article
              key={sample.slug}
              className="flex flex-col justify-between rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"
            >
              <div>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2 py-0.5 font-mono text-[10px] text-[var(--accent-blue)]">
                    {sample.market}
                  </span>
                  <span className="font-mono text-[10px] text-[var(--text-muted)]">
                    {sample.category}
                  </span>
                </div>
                <h2 className="mt-2.5 text-base font-semibold">{sample.title}</h2>
                <p className="mt-1.5 text-xs leading-relaxed text-[var(--text-muted)]">
                  {sample.summary}
                </p>

                <div className="mt-3 flex flex-wrap gap-1.5 font-mono text-[10px] tabular-nums">
                  <span className="rounded bg-[var(--bg-elevated)] px-2 py-0.5">
                    {sample.default_symbol} ({sample.timeframe})
                  </span>
                  <span className="rounded bg-[var(--bg-elevated)] px-2 py-0.5 text-[var(--text-muted)]">
                    {sample.india_segment || sample.commission_model}
                  </span>
                </div>

                <div className="mt-2 flex flex-wrap gap-1.5 font-mono text-[10px] tabular-nums">
                  {Object.entries(sample.params).map(([k, v]) => (
                    <span
                      key={k}
                      className="rounded border border-[var(--border-subtle)] px-1.5 py-0.5 text-[var(--text-muted)]"
                    >
                      {k}={v}
                    </span>
                  ))}
                </div>
              </div>

              <div className="mt-4 flex flex-wrap gap-2 border-t border-[var(--border-subtle)] pt-3.5">
                <button
                  type="button"
                  onClick={() => setPreviewSample(sample)}
                  className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium hover:border-[var(--accent-blue)]"
                >
                  <Eye className="h-3.5 w-3.5" />
                  Preview Code
                </button>
                <button
                  type="button"
                  disabled={cloningSlug === sample.slug}
                  onClick={() => void handleClone(sample.slug)}
                  className="inline-flex flex-1 items-center justify-center gap-1 rounded bg-[var(--accent-blue)] px-3 py-1.5 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-50"
                >
                  <Rocket className="h-3.5 w-3.5" />
                  {cloningSlug === sample.slug ? 'Cloning…' : 'Clone to My Projects'}
                </button>
              </div>
            </article>
          ))}
        </section>
      )}

      {previewSample && (
        <div
          role="presentation"
          onClick={() => setPreviewSample(null)}
          className="fixed inset-0 z-50 grid place-items-center bg-black/65 p-4"
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label={previewSample.title}
            onClick={(e) => e.stopPropagation()}
            className="flex max-h-[85vh] w-full max-w-3xl flex-col overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]"
          >
            <div className="flex items-center justify-between border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-4 py-3">
              <div className="flex items-center gap-2">
                <Code2 className="h-4 w-4 text-[var(--accent-blue)]" />
                <span className="text-sm font-semibold">{previewSample.title}</span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => void handleCopyCode(previewSample)}
                  className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1 text-xs"
                >
                  {copiedSlug === previewSample.slug ? (
                    <Check className="h-3.5 w-3.5 text-[var(--accent-emerald)]" />
                  ) : (
                    <Copy className="h-3.5 w-3.5" />
                  )}
                  {copiedSlug === previewSample.slug ? 'Copied' : 'Copy'}
                </button>
                <button
                  type="button"
                  onClick={() => setPreviewSample(null)}
                  aria-label="Close code preview"
                  className="rounded p-1 text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>
            <pre className="overflow-auto bg-[var(--bg-canvas)] p-4 font-mono text-xs leading-relaxed text-[var(--text-primary)]">
              <code>{previewSample.code}</code>
            </pre>
            <div className="flex items-center justify-between border-t border-[var(--border-subtle)] px-4 py-3 text-xs">
              <span className="font-mono text-[var(--text-muted)]">
                Symbol: {previewSample.default_symbol} • Model: {previewSample.commission_model}
              </span>
              <button
                type="button"
                disabled={cloningSlug === previewSample.slug}
                onClick={() => void handleClone(previewSample.slug)}
                className="inline-flex items-center gap-1 rounded bg-[var(--accent-emerald)] px-3.5 py-1.5 font-semibold text-white"
              >
                <Rocket className="h-3.5 w-3.5" />
                Clone & Open in Lab
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
