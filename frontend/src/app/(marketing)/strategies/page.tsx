'use client'

import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import { ArrowRight, Bookmark, Rocket, Search, ThumbsUp } from 'lucide-react'
import {
  clonePublicStrategy,
  fetchPublicStrategies,
  votePublicStrategy,
} from '@/lib/api'
import type { ProjectMarketPreset, PublicStrategyItem } from '@/lib/types'

function EquitySparkline({ points }: { points: number[] }) {
  if (!points || points.length < 2) return null
  const min = Math.min(...points)
  const max = Math.max(...points)
  const span = Math.max(max - min, 0.001)
  const w = 180
  const h = 44
  const d = points
    .map((val, idx) => {
      const x = (idx / (points.length - 1)) * w
      const y = h - 4 - ((val - min) / span) * (h - 8)
      return `${idx === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`
    })
    .join(' ')
  const positive = points[points.length - 1] >= points[0]
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="h-11 w-full" aria-hidden="true">
      <path
        d={d}
        fill="none"
        stroke={positive ? 'var(--accent-emerald)' : 'var(--accent-crimson)'}
        strokeWidth="2"
      />
    </svg>
  )
}

export default function StrategyExplorerPage() {
  const [items, setItems] = useState<PublicStrategyItem[]>([])
  const [market, setMarket] = useState<'ALL' | ProjectMarketPreset>('ALL')
  const [sortBy, setSortBy] = useState<'upvotes' | 'sharpe' | 'recent'>('upvotes')
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const rows = await fetchPublicStrategies({
        market: market === 'ALL' ? undefined : market,
        sort_by: sortBy,
        search: search.trim() || undefined,
      })
      setItems(rows)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load published strategies.')
    } finally {
      setLoading(false)
    }
  }, [market, search, sortBy])

  useEffect(() => {
    void load()
  }, [load])

  async function handleVote(id: string, action: 'upvote' | 'bookmark') {
    try {
      const res = await votePublicStrategy(id, action)
      setItems((prev) =>
        prev.map((row) =>
          row.id === id ? { ...row, upvotes: res.upvotes, bookmarks: res.bookmarks } : row,
        ),
      )
    } catch {
      // Ignore vote error
    }
  }

  async function handleClone(id: string) {
    try {
      const res = await clonePublicStrategy(id)
      window.location.assign(`/lab/${res.project_id}`)
    } catch (err) {
      setError(
        err instanceof Error
          ? `${err.message} (Sign in at /login to clone into your workspace.)`
          : 'Clone failed.',
      )
    }
  }

  return (
    <div className="mx-auto max-w-[1440px] space-y-6 px-4 py-10 sm:px-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-emerald)]">
            Community Showcase
          </p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">Strategy Explorer</h1>
          <p className="mt-1 max-w-2xl text-sm text-[var(--text-muted)]">
            Discover sanitized community strategies shared from QuantLoom Lab snapshots—no credentials or balances exposed. Clone into your workspace in one click.
          </p>
        </div>
        <div className="flex gap-2">
          <Link
            href="/samples"
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 py-2 text-xs font-medium hover:border-[var(--accent-blue)]"
          >
            21 Verified Samples
          </Link>
          <Link
            href="/lab"
            className="rounded-md bg-[var(--accent-blue)] px-3.5 py-2 text-xs font-semibold text-white"
          >
            Publish from Lab
          </Link>
        </div>
      </header>

      <section className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
        <div className="flex flex-wrap gap-1.5">
          {(['ALL', 'CRYPTO', 'INDIA_NSE_NFO', 'US_EQUITIES'] as const).map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => setMarket(m)}
              className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                market === m
                  ? 'bg-[var(--accent-blue)] text-white'
                  : 'border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)]'
              }`}
            >
              {m}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-[var(--text-muted)]" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search strategies..."
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] py-1.5 pl-8 pr-3 text-xs"
            />
          </label>
          <select
            aria-label="Sort strategies"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as 'upvotes' | 'sharpe' | 'recent')}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
          >
            <option value="upvotes">Top Upvoted</option>
            <option value="sharpe">Highest Sharpe</option>
            <option value="recent">Newest</option>
          </select>
        </div>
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
          Loading Strategy Explorer…
        </div>
      ) : (
        <section className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
          {items.map((item) => {
            const verdict = item.metrics?.verdict
            const sharpe = item.metrics?.sharpe_ratio
            const cagr = item.metrics?.cagr_pct
            const dd = item.metrics?.max_drawdown_pct
            return (
              <article
                key={item.id}
                className="flex flex-col justify-between rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"
              >
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[10px]">
                    <span className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2 py-0.5 text-[var(--accent-blue)]">
                      {item.market_preset} • {item.symbol}
                    </span>
                    {verdict && (
                      <span
                        className={`rounded px-2 py-0.5 font-semibold ${
                          verdict === 'PAPER-READY'
                            ? 'bg-[color-mix(in_srgb,var(--accent-emerald)_15%,transparent)] text-[var(--accent-emerald)]'
                            : 'bg-[color-mix(in_srgb,var(--accent-crimson)_15%,transparent)] text-[var(--accent-crimson)]'
                        }`}
                      >
                        {verdict}
                      </span>
                    )}
                  </div>

                  <h2 className="mt-2.5 text-lg font-semibold">
                    <Link href={`/strategies/${item.id}`} className="hover:text-[var(--accent-blue)]">
                      {item.title}
                    </Link>
                  </h2>
                  <p className="mt-1 text-[11px] text-[var(--text-muted)]">by {item.author_name}</p>
                  <p className="mt-2 line-clamp-2 text-xs text-[var(--text-muted)]">{item.summary}</p>

                  <div className="mt-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2">
                    <EquitySparkline points={item.sparkline} />
                  </div>

                  <div className="mt-3 grid grid-cols-3 gap-2 font-mono text-[11px] tabular-nums">
                    <div className="rounded bg-[var(--bg-elevated)] px-2 py-1">
                      <span className="block text-[9px] text-[var(--text-muted)]">Sharpe</span>
                      <span className="font-semibold">
                        {typeof sharpe === 'number' ? sharpe.toFixed(2) : '—'}
                      </span>
                    </div>
                    <div className="rounded bg-[var(--bg-elevated)] px-2 py-1">
                      <span className="block text-[9px] text-[var(--text-muted)]">CAGR</span>
                      <span className="font-semibold text-[var(--accent-emerald)]">
                        {typeof cagr === 'number' ? `${cagr.toFixed(1)}%` : '—'}
                      </span>
                    </div>
                    <div className="rounded bg-[var(--bg-elevated)] px-2 py-1">
                      <span className="block text-[9px] text-[var(--text-muted)]">Max DD</span>
                      <span className="font-semibold text-[var(--accent-crimson)]">
                        {typeof dd === 'number' ? `${dd.toFixed(1)}%` : '—'}
                      </span>
                    </div>
                  </div>
                </div>

                <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-[var(--border-subtle)] pt-3.5">
                  <button
                    type="button"
                    onClick={() => void handleVote(item.id, 'upvote')}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono text-[11px] tabular-nums hover:border-[var(--accent-blue)]"
                  >
                    <ThumbsUp className="h-3 w-3" />
                    {item.upvotes}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleVote(item.id, 'bookmark')}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono text-[11px] tabular-nums hover:border-[var(--accent-amber)]"
                  >
                    <Bookmark className="h-3 w-3" />
                    {item.bookmarks}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleClone(item.id)}
                    className="inline-flex flex-1 items-center justify-center gap-1 rounded bg-[var(--accent-blue)] px-3 py-1.5 text-xs font-semibold text-white"
                  >
                    <Rocket className="h-3 w-3" />
                    Clone
                  </button>
                  <Link
                    href={`/strategies/${item.id}`}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs"
                  >
                    Inspect
                    <ArrowRight className="h-3 w-3" />
                  </Link>
                </div>
              </article>
            )
          })}
        </section>
      )}
    </div>
  )
}
