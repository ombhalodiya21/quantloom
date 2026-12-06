'use client'

import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import { MessageSquare, Plus, ThumbsUp } from 'lucide-react'
import {
  addResearchComment,
  createResearchPost,
  fetchResearchPosts,
  upvoteResearchPost,
} from '@/lib/api'
import type { ResearchPostItem } from '@/lib/types'

export default function CommunityResearchFeedPage() {
  const [posts, setPosts] = useState<ResearchPostItem[]>([])
  const [commentMap, setCommentMap] = useState<Record<string, string>>({})
  const [publishOpen, setPublishOpen] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      setPosts(await fetchResearchPosts())
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load shared research.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  async function handlePublish(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const fd = new FormData(e.currentTarget)
    const tags = String(fd.get('tags') || '')
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
    try {
      await createResearchPost({
        title: String(fd.get('title') || ''),
        summary: String(fd.get('summary') || ''),
        body: String(fd.get('body') || ''),
        tags,
      })
      setPublishOpen(false)
      await load()
    } catch (err) {
      setError(
        err instanceof Error
          ? `${err.message} (Sign in at /login to publish research notes.)`
          : 'Publish failed.',
      )
    }
  }

  async function handleComment(postId: string) {
    const body = (commentMap[postId] || '').trim()
    if (!body) return
    try {
      await addResearchComment(postId, body)
      setCommentMap((prev) => ({ ...prev, [postId]: '' }))
      await load()
    } catch (err) {
      setError(
        err instanceof Error
          ? `${err.message} (Sign in at /login to comment.)`
          : 'Comment failed.',
      )
    }
  }

  return (
    <div className="mx-auto max-w-[1160px] space-y-6 px-4 py-10 sm:px-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-emerald)]">
            Peer Quantitative Research
          </p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">Shared Research Feed</h1>
          <p className="mt-1 text-sm text-[var(--text-muted)]">
            Walk-forward notes, market microstructure studies, and sanitized backtest snapshots from the QuantLoom community.
          </p>
        </div>
        <div className="flex gap-2">
          <Link
            href="/community/forum"
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 py-2 text-xs font-medium hover:border-[var(--accent-blue)]"
          >
            Q&amp;A Forum
          </Link>
          <button
            type="button"
            onClick={() => setPublishOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-white"
          >
            <Plus className="h-3.5 w-3.5" />
            Share Analysis
          </button>
        </div>
      </header>

      {error && (
        <div className="rounded-lg border border-[var(--accent-amber)] bg-[var(--bg-surface)] px-4 py-3 text-xs text-[var(--accent-amber)]">
          {error}
        </div>
      )}

      {loading ? (
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center text-sm text-[var(--text-muted)]">
          Loading shared research feed…
        </div>
      ) : (
        <section className="space-y-5">
          {posts.map((post) => (
            <article
              key={post.id}
              className="space-y-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap gap-1.5 font-mono text-[10px]">
                    {post.tags.map((t) => (
                      <span
                        key={t}
                        className="rounded bg-[var(--bg-elevated)] px-2 py-0.5 text-[var(--accent-blue)]"
                      >
                        #{t}
                      </span>
                    ))}
                  </div>
                  <h2 className="mt-2 text-xl font-bold">{post.title}</h2>
                  <p className="mt-1 font-mono text-[11px] text-[var(--text-muted)]">
                    {post.author_name} • {new Date(post.created_at).toLocaleDateString()}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    const res = await upvoteResearchPost(post.id)
                    setPosts((prev) =>
                      prev.map((row) => (row.id === post.id ? { ...row, upvotes: res.upvotes } : row)),
                    )
                  }}
                  className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-mono text-xs tabular-nums"
                >
                  <ThumbsUp className="h-3.5 w-3.5" />
                  {post.upvotes}
                </button>
              </div>

              {post.summary && (
                <p className="text-sm font-medium text-[var(--text-primary)]">{post.summary}</p>
              )}
              <p className="whitespace-pre-wrap text-sm leading-relaxed text-[var(--text-muted)]">
                {post.body}
              </p>

              {Object.keys(post.snapshot_metrics || {}).length > 0 && (
                <div className="flex flex-wrap gap-2 font-mono text-xs tabular-nums">
                  {typeof post.snapshot_metrics.sharpe_ratio === 'number' && (
                    <span className="rounded bg-[var(--bg-elevated)] px-2.5 py-1">
                      Sharpe {post.snapshot_metrics.sharpe_ratio.toFixed(2)}
                    </span>
                  )}
                  {typeof post.snapshot_metrics.cagr_pct === 'number' && (
                    <span className="rounded bg-[var(--bg-elevated)] px-2.5 py-1 text-[var(--accent-emerald)]">
                      CAGR {post.snapshot_metrics.cagr_pct.toFixed(1)}%
                    </span>
                  )}
                  {typeof post.snapshot_metrics.max_drawdown_pct === 'number' && (
                    <span className="rounded bg-[var(--bg-elevated)] px-2.5 py-1 text-[var(--accent-crimson)]">
                      Max DD {post.snapshot_metrics.max_drawdown_pct.toFixed(1)}%
                    </span>
                  )}
                </div>
              )}

              <div className="space-y-2 border-t border-[var(--border-subtle)] pt-3">
                <p className="inline-flex items-center gap-1.5 font-mono text-[11px] text-[var(--text-muted)]">
                  <MessageSquare className="h-3.5 w-3.5" />
                  Comments ({post.comments.length})
                </p>
                {post.comments.map((c) => (
                  <div
                    key={c.id}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs"
                  >
                    <span className="font-mono font-semibold">{c.author_name}: </span>
                    <span className="text-[var(--text-muted)]">{c.body}</span>
                  </div>
                ))}
                <div className="flex gap-2">
                  <input
                    value={commentMap[post.id] || ''}
                    onChange={(e) =>
                      setCommentMap((prev) => ({ ...prev, [post.id]: e.target.value }))
                    }
                    placeholder="Add peer review comment..."
                    className="flex-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs"
                  />
                  <button
                    type="button"
                    onClick={() => void handleComment(post.id)}
                    className="rounded bg-[var(--accent-blue)] px-3 py-1.5 text-xs font-semibold text-white"
                  >
                    Comment
                  </button>
                </div>
              </div>
            </article>
          ))}
        </section>
      )}

      {publishOpen && (
        <div role="presentation" className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4">
          <form
            role="dialog"
            aria-modal="true"
            onSubmit={(e) => void handlePublish(e)}
            className="w-full max-w-lg space-y-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6"
          >
            <div className="flex justify-between">
              <h2 className="text-lg font-semibold">Share Quantitative Analysis</h2>
              <button type="button" onClick={() => setPublishOpen(false)} aria-label="Close">
                ×
              </button>
            </div>
            <label className="grid gap-1 text-xs">
              Title
              <input
                name="title"
                required
                minLength={3}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
              />
            </label>
            <label className="grid gap-1 text-xs">
              Summary
              <input
                name="summary"
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
              />
            </label>
            <label className="grid gap-1 text-xs">
              Tags
              <input
                name="tags"
                defaultValue="backtesting, strategies"
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-xs"
              />
            </label>
            <label className="grid gap-1 text-xs">
              Methodology &amp; Findings
              <textarea
                name="body"
                required
                minLength={5}
                rows={4}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
              />
            </label>
            <button className="w-full rounded-md bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-white">
              Publish Research Post
            </button>
          </form>
        </div>
      )}
    </div>
  )
}
