'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { useEffect, useState } from 'react'
import { ArrowLeft, Bookmark, Check, Copy, Rocket, ThumbsUp } from 'lucide-react'
import { clonePublicStrategy, fetchPublicStrategy, votePublicStrategy } from '@/lib/api'
import type { PublicStrategyItem } from '@/lib/types'

export default function StrategyDetailPage() {
  const params = useParams<{ id: string }>()
  const id = String(params?.id || '')

  const [item, setItem] = useState<PublicStrategyItem | null>(null)
  const [copied, setCopied] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!id) return
    void fetchPublicStrategy(id)
      .then(setItem)
      .catch((err) => setError(err instanceof Error ? err.message : 'Unable to load strategy.'))
      .finally(() => setLoading(false))
  }, [id])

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
      ) : !item ? (
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center text-sm text-[var(--text-muted)]">
          Strategy not found.
        </div>
      ) : (
        <>
          <header className="flex flex-wrap items-start justify-between gap-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6">
            <div>
              <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                <span className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2 py-0.5 text-[var(--accent-blue)]">
                  {item.market_preset} • {item.symbol} ({item.timeframe})
                </span>
                {item.metrics?.verdict && (
                  <span className="rounded bg-[color-mix(in_srgb,var(--accent-emerald)_15%,transparent)] px-2 py-0.5 font-semibold text-[var(--accent-emerald)]">
                    {item.metrics.verdict}
                  </span>
                )}
              </div>
              <h1 className="mt-2.5 text-2xl font-bold">{item.title}</h1>
              <p className="mt-1 text-xs text-[var(--text-muted)]">
                Published by {item.author_name} • {new Date(item.created_at).toLocaleDateString()}
              </p>
              <p className="mt-3 max-w-2xl text-sm text-[var(--text-muted)]">{item.summary}</p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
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
                Clone into My Projects
              </button>
            </div>
          </header>

          <section className="grid gap-3 sm:grid-cols-4">
            {[
              ['Sharpe Ratio', item.metrics?.sharpe_ratio, ''],
              ['CAGR', item.metrics?.cagr_pct, '%'],
              ['Max Drawdown', item.metrics?.max_drawdown_pct, '%'],
              ['Win Rate', item.metrics?.win_rate_pct, '%'],
            ].map(([label, val, suffix]) => (
              <div
                key={String(label)}
                className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4"
              >
                <p className="font-mono text-[10px] uppercase text-[var(--text-muted)]">{label}</p>
                <p className="mt-1 font-mono text-xl font-bold tabular-nums">
                  {typeof val === 'number' ? `${val.toFixed(2)}${suffix}` : '—'}
                </p>
              </div>
            ))}
          </section>

          {item.code && (
            <section className="overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
              <div className="flex items-center justify-between border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-4 py-2.5 text-xs">
                <span className="font-mono font-semibold">strategy.py (AST-Validated Clean Room)</span>
                <button
                  type="button"
                  onClick={async () => {
                    await navigator.clipboard.writeText(item.code || '')
                    setCopied(true)
                    window.setTimeout(() => setCopied(false), 1800)
                  }}
                  className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1 text-[11px]"
                >
                  {copied ? <Check className="h-3 w-3 text-[var(--accent-emerald)]" /> : <Copy className="h-3 w-3" />}
                  {copied ? 'Copied' : 'Copy'}
                </button>
              </div>
              <pre className="overflow-x-auto bg-[var(--bg-canvas)] p-4 font-mono text-xs leading-relaxed">
                <code>{item.code}</code>
              </pre>
            </section>
          )}
        </>
      )}
    </div>
  )
}
