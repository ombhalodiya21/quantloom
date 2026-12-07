'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { useCallback, useEffect, useState } from 'react'
import { ArrowLeft, Bookmark, Check, Copy, Rocket, Star, ThumbsUp } from 'lucide-react'
import {
  clonePublicStrategy,
  fetchPublicStrategy,
  ratePublicStrategy,
  votePublicStrategy,
} from '@/lib/api'
import type { PublicStrategyItem } from '@/lib/types'

export default function StrategyDetailPage() {
  const params = useParams<{ id: string }>()
  const id = String(params?.id || '')

  const [item, setItem] = useState<PublicStrategyItem | null>(null)
  const [stars, setStars] = useState(5)
  const [reviewText, setReviewText] = useState('')
  const [submittingRating, setSubmittingRating] = useState(false)
  const [ratingNotice, setRatingNotice] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const loadDetail = useCallback(async () => {
    if (!id) return
    try {
      const data = await fetchPublicStrategy(id)
      setItem(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load strategy.')
    } finally {
      setLoading(false)
    }
  }, [id])

  useEffect(() => {
    void loadDetail()
  }, [loadDetail])

  async function handleClone() {
    if (!item) return
    try {
      const res = await clonePublicStrategy(item.id)
      window.location.assign(`/lab/${res.project_id}`)
    } catch (err) {
      setError(
        err instanceof Error
          ? `${err.message} (Sign in at /login to clone into your projects.)`
          : 'Clone failed.',
      )
    }
  }

  async function handleSubmitRating(e: React.FormEvent) {
    e.preventDefault()
    if (!item) return
    setSubmittingRating(true)
    setRatingNotice(null)
    try {
      const res = await ratePublicStrategy(item.id, { stars, review: reviewText })
      setItem((prev) =>
        prev ? { ...prev, avg_rating: res.avg_rating, rating_count: res.rating_count } : prev,
      )
      setReviewText('')
      setRatingNotice(`Saved ${res.stars}★ rating.`)
      await loadDetail()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign in at /login to rate strategies.')
    } finally {
      setSubmittingRating(false)
    }
  }

  return (
    <div className="mx-auto max-w-[1160px] space-y-6 px-4 py-10 sm:px-8">
      <Link
        href="/strategies"
        className="inline-flex items-center gap-1.5 text-xs text-[var(--text-muted)] hover:text-[var(--accent-blue)]"
      >
        <ArrowLeft className="h-3.5 w-3.5" />
        Back to Strategy Explorer
      </Link>

      {error && (
        <div className="rounded-lg border border-[var(--accent-amber)] bg-[var(--bg-surface)] px-4 py-3 text-xs text-[var(--accent-amber)]">
          {error}
        </div>
      )}

      {loading ? (
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center text-sm text-[var(--text-muted)]">
          Loading published strategy…
        </div>
      ) : (
        item && (
          <>
            <header className="flex flex-wrap items-start justify-between gap-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6">
              <div>
                <p className="font-mono text-[10px] uppercase tracking-wider text-[var(--accent-emerald)]">
                  {item.market_preset} • {item.symbol} • {item.timeframe}
                </p>
                <h1 className="mt-1 text-2xl font-bold">{item.title}</h1>
                <p className="mt-1 text-xs text-[var(--text-muted)]">
                  Published by {item.author_name} • {item.clone_count ?? 0} clones • ★{' '}
                  {(item.avg_rating ?? 0).toFixed(2)} ({item.rating_count ?? 0} ratings)
                </p>
                <p className="mt-3 max-w-2xl text-sm text-[var(--text-muted)]">{item.summary}</p>
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={async () => {
                    const res = await votePublicStrategy(item.id, 'upvote')
                    setItem((prev) => (prev ? { ...prev, upvotes: res.upvotes } : prev))
                  }}
                  className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-xs tabular-nums"
                >
                  <ThumbsUp className="h-3.5 w-3.5" />
                  {item.upvotes}
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    const res = await votePublicStrategy(item.id, 'bookmark')
                    setItem((prev) => (prev ? { ...prev, bookmarks: res.bookmarks } : prev))
                  }}
                  className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-xs tabular-nums"
                >
                  <Bookmark className="h-3.5 w-3.5" />
                  {item.bookmarks}
                </button>
                <button
                  type="button"
                  onClick={() => void handleClone()}
                  className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-white"
                >
                  <Rocket className="h-3.5 w-3.5" />
                  Clone into Lab
                </button>
              </div>
            </header>

            <section className="grid gap-3 sm:grid-cols-5">
              {[
                ['DSR Score', item.dsr_score ?? item.metrics?.dsr_score, ''],
                ['Sharpe Ratio', item.sharpe ?? item.metrics?.sharpe_ratio, ''],
                ['CAGR', item.cagr ?? item.metrics?.cagr_pct, '%'],
                ['Max Drawdown', item.max_drawdown ?? item.metrics?.max_drawdown_pct, '%'],
                ['Trades', item.trade_count ?? item.metrics?.trade_count, ''],
              ].map(([label, val, suffix]) => (
                <div
                  key={String(label)}
                  className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4"
                >
                  <p className="font-mono text-[10px] uppercase text-[var(--text-muted)]">{label}</p>
                  <p className="mt-1 font-mono text-xl font-bold tabular-nums">
                    {typeof val === 'number'
                      ? `${label === 'Trades' ? val : val.toFixed(2)}${suffix}`
                      : '—'}
                  </p>
                </div>
              ))}
            </section>

            {item.code && (
              <section className="overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
                <div className="flex items-center justify-between border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-4 py-2.5 text-xs">
                  <span className="font-mono font-semibold">
                    strategy.py (AST-Validated Clean Room)
                  </span>
                  <button
                    type="button"
                    onClick={async () => {
                      await navigator.clipboard.writeText(item.code || '')
                      setCopied(true)
                      window.setTimeout(() => setCopied(false), 1800)
                    }}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1 text-[11px]"
                  >
                    {copied ? (
                      <Check className="h-3 w-3 text-[var(--accent-emerald)]" />
                    ) : (
                      <Copy className="h-3 w-3" />
                    )}
                    {copied ? 'Copied' : 'Copy'}
                  </button>
                </div>
                <pre className="overflow-x-auto bg-[var(--bg-canvas)] p-4 font-mono text-xs leading-relaxed">
                  <code>{item.code}</code>
                </pre>
              </section>
            )}

            <section className="grid gap-5 lg:grid-cols-12">
              <form
                onSubmit={(e) => void handleSubmitRating(e)}
                className="space-y-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 lg:col-span-5"
              >
                <h2 className="text-sm font-semibold">Rate &amp; Review Strategy</h2>
                <div className="flex items-center gap-1.5">
                  {[1, 2, 3, 4, 5].map((n) => (
                    <button
                      key={n}
                      type="button"
                      onClick={() => setStars(n)}
                      aria-label={`Rate ${n} stars`}
                      className={`rounded p-1 ${
                        n <= stars ? 'text-[var(--accent-amber)]' : 'text-[var(--text-muted)]'
                      }`}
                    >
                      <Star className={`h-5 w-5 ${n <= stars ? 'fill-current' : ''}`} />
                    </button>
                  ))}
                  <span className="ml-2 font-mono text-xs tabular-nums">{stars} / 5</span>
                </div>
                <textarea
                  value={reviewText}
                  onChange={(e) => setReviewText(e.target.value)}
                  rows={3}
                  placeholder="Optional review (slippage resilience, drawdown notes...)"
                  className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-xs"
                />
                {ratingNotice && (
                  <p className="text-xs text-[var(--accent-emerald)]">{ratingNotice}</p>
                )}
                <button
                  type="submit"
                  disabled={submittingRating}
                  className="rounded bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-white disabled:opacity-50"
                >
                  {submittingRating ? 'Submitting…' : 'Submit Rating'}
                </button>
              </form>

              <div className="space-y-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 lg:col-span-7">
                <h2 className="text-sm font-semibold">
                  Community Reviews ({item.rating_count ?? 0})
                </h2>
                {!item.reviews?.length ? (
                  <p className="text-xs text-[var(--text-muted)]">
                    No written reviews yet. Be the first to rate after running a backtest!
                  </p>
                ) : (
                  <ul className="space-y-2.5">
                    {item.reviews.map((rev) => (
                      <li
                        key={rev.id}
                        className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs"
                      >
                        <div className="flex items-center justify-between font-mono text-[10px]">
                          <span className="text-[var(--accent-amber)]">
                            {'★'.repeat(rev.stars)}
                          </span>
                          <span className="text-[var(--text-muted)]">
                            {new Date(rev.updated_at).toLocaleDateString()}
                          </span>
                        </div>
                        {rev.review && <p className="mt-1.5 text-[var(--text-primary)]">{rev.review}</p>}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </section>
          </>
        )
      )}
    </div>
  )
}
