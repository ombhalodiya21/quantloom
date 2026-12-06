'use client'

import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import { CheckCircle2, MessageSquare, Plus, Search, ThumbsUp } from 'lucide-react'
import {
  acceptForumReply,
  addForumReply,
  createForumPost,
  fetchForumPost,
  fetchForumPosts,
  upvoteForumPost,
  upvoteForumReply,
} from '@/lib/api'
import type { ForumPostItem } from '@/lib/types'

const FORUM_TAGS = ['ALL', 'binance', 'kotak-neo', 'sebi-2026', 'backtesting', 'strategies']

export default function CommunityForumPage() {
  const [posts, setPosts] = useState<ForumPostItem[]>([])
  const [activePost, setActivePost] = useState<ForumPostItem | null>(null)
  const [tag, setTag] = useState('ALL')
  const [search, setSearch] = useState('')
  const [askOpen, setAskOpen] = useState(false)
  const [replyText, setReplyText] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const loadPosts = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const list = await fetchForumPosts({
        tag: tag === 'ALL' ? undefined : tag,
        search: search.trim() || undefined,
      })
      setPosts(list)
      if (list[0]) {
        const detail = await fetchForumPost(list[0].id)
        setActivePost(detail)
      } else {
        setActivePost(null)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load discussions.')
    } finally {
      setLoading(false)
    }
  }, [search, tag])

  useEffect(() => {
    void loadPosts()
  }, [loadPosts])

  async function selectPost(postId: string) {
    try {
      setActivePost(await fetchForumPost(postId))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load thread.')
    }
  }

  async function handleAsk(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const fd = new FormData(e.currentTarget)
    const rawTags = String(fd.get('tags') || '')
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
    try {
      const created = await createForumPost({
        title: String(fd.get('title') || ''),
        body: String(fd.get('body') || ''),
        tags: rawTags,
      })
      setAskOpen(false)
      await loadPosts()
      await selectPost(created.id)
    } catch (err) {
      setError(
        err instanceof Error
          ? `${err.message} (Sign in at /login to ask questions.)`
          : 'Failed to create discussion.',
      )
    }
  }

  async function handleAddReply(e: React.FormEvent) {
    e.preventDefault()
    if (!activePost || !replyText.trim()) return
    try {
      await addForumReply(activePost.id, replyText)
      setReplyText('')
      await selectPost(activePost.id)
    } catch (err) {
      setError(
        err instanceof Error
          ? `${err.message} (Sign in at /login to post replies.)`
          : 'Reply failed.',
      )
    }
  }

  return (
    <div className="mx-auto max-w-[1440px] space-y-6 px-4 py-10 sm:px-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-emerald)]">
            QuantLoom Community
          </p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">Quant Q&amp;A Forum</h1>
          <p className="mt-1 text-sm text-[var(--text-muted)]">
            Discuss Binance 2026 WS API streams, Kotak Neo SEBI 2026 compliance, backtesting rigor, and strategy execution.
          </p>
        </div>
        <div className="flex gap-2">
          <Link
            href="/community/research"
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 py-2 text-xs font-medium hover:border-[var(--accent-blue)]"
          >
            Shared Research Feed
          </Link>
          <button
            type="button"
            onClick={() => setAskOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-white"
          >
            <Plus className="h-3.5 w-3.5" />
            Ask Question
          </button>
        </div>
      </header>

      <section className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
        <div className="flex flex-wrap gap-1.5">
          {FORUM_TAGS.map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => setTag(t)}
              className={`rounded-md px-3 py-1 font-mono text-xs transition ${
                tag === t
                  ? 'bg-[var(--accent-blue)] text-white'
                  : 'border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)]'
              }`}
            >
              {t === 'ALL' ? 'All Tags' : `#${t}`}
            </button>
          ))}
        </div>

        <label className="relative min-w-60">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-[var(--text-muted)]" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search discussions..."
            className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] py-1.5 pl-8 pr-3 text-xs"
          />
        </label>
      </section>

      {error && (
        <div className="rounded-lg border border-[var(--accent-amber)] bg-[var(--bg-surface)] px-4 py-3 text-xs text-[var(--accent-amber)]">
          {error}
        </div>
      )}

      {loading ? (
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center text-sm text-[var(--text-muted)]">
          Loading Q&amp;A threads…
        </div>
      ) : (
        <div className="grid gap-5 lg:grid-cols-12">
          <section className="space-y-2.5 lg:col-span-5">
            {posts.map((post) => {
              const selected = activePost?.id === post.id
              return (
                <button
                  key={post.id}
                  type="button"
                  onClick={() => void selectPost(post.id)}
                  className={`w-full rounded-xl border p-4 text-left transition ${
                    selected
                      ? 'border-[var(--accent-blue)] bg-[var(--bg-surface)]'
                      : 'border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:border-[var(--accent-blue)]'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[10px]">
                    <div className="flex flex-wrap gap-1">
                      {post.tags.map((tg) => (
                        <span
                          key={tg}
                          className="rounded bg-[var(--bg-elevated)] px-1.5 py-0.5 text-[var(--accent-blue)]"
                        >
                          #{tg}
                        </span>
                      ))}
                    </div>
                    {post.has_accepted_answer && (
                      <span className="inline-flex items-center gap-1 text-[var(--accent-emerald)]">
                        <CheckCircle2 className="h-3 w-3" />
                        Solved
                      </span>
                    )}
                  </div>
                  <h2 className="mt-2 text-sm font-semibold">{post.title}</h2>
                  <div className="mt-2 flex items-center gap-4 font-mono text-[10px] tabular-nums text-[var(--text-muted)]">
                    <span>{post.author_name}</span>
                    <span>↑ {post.upvotes}</span>
                    <span className="inline-flex items-center gap-1">
                      <MessageSquare className="h-3 w-3" />
                      {post.reply_count ?? 0}
                    </span>
                  </div>
                </button>
              )
            })}
          </section>

          <section className="lg:col-span-7">
            {activePost ? (
              <div className="space-y-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h2 className="text-xl font-bold">{activePost.title}</h2>
                    <p className="mt-1 font-mono text-[11px] text-[var(--text-muted)]">
                      {activePost.author_name} • {new Date(activePost.created_at).toLocaleString()}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={async () => {
                      const res = await upvoteForumPost(activePost.id)
                      setActivePost((prev) => (prev ? { ...prev, upvotes: res.upvotes } : prev))
                    }}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-mono text-xs tabular-nums"
                  >
                    <ThumbsUp className="h-3.5 w-3.5" />
                    {activePost.upvotes}
                  </button>
                </div>

                <p className="whitespace-pre-wrap rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 text-sm leading-relaxed text-[var(--text-primary)]">
                  {activePost.body}
                </p>

                <div className="space-y-3 border-t border-[var(--border-subtle)] pt-4">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                    Answers ({activePost.replies?.length || 0})
                  </h3>

                  {(activePost.replies || []).map((reply) => (
                    <div
                      key={reply.id}
                      className={`rounded-lg border p-3.5 text-sm ${
                        reply.is_accepted_answer
                          ? 'border-[var(--accent-emerald)] bg-[color-mix(in_srgb,var(--accent-emerald)_8%,transparent)]'
                          : 'border-[var(--border-subtle)] bg-[var(--bg-canvas)]'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2 text-xs">
                        <span className="font-mono font-semibold">{reply.author_name}</span>
                        <div className="flex items-center gap-2">
                          {reply.is_accepted_answer && (
                            <span className="inline-flex items-center gap-1 font-mono text-[10px] font-semibold text-[var(--accent-emerald)]">
                              <CheckCircle2 className="h-3 w-3" />
                              Accepted Answer
                            </span>
                          )}
                          <button
                            type="button"
                            onClick={async () => {
                              await upvoteForumReply(activePost.id, reply.id)
                              await selectPost(activePost.id)
                            }}
                            className="rounded border border-[var(--border-subtle)] px-2 py-0.5 font-mono text-[10px] tabular-nums"
                          >
                            ↑ {reply.upvotes}
                          </button>
                          <button
                            type="button"
                            onClick={async () => {
                              try {
                                await acceptForumReply(activePost.id, reply.id)
                                await selectPost(activePost.id)
                              } catch (err) {
                                setError(
                                  err instanceof Error ? err.message : 'Only question author can accept.',
                                )
                              }
                            }}
                            className="rounded border border-[var(--border-subtle)] px-2 py-0.5 text-[10px]"
                          >
                            Accept
                          </button>
                        </div>
                      </div>
                      <p className="mt-2 whitespace-pre-wrap text-xs leading-relaxed text-[var(--text-primary)]">
                        {reply.body}
                      </p>
                    </div>
                  ))}

                  <form onSubmit={(e) => void handleAddReply(e)} className="space-y-2 pt-2">
                    <textarea
                      rows={3}
                      value={replyText}
                      onChange={(e) => setReplyText(e.target.value)}
                      placeholder="Write a helpful technical answer..."
                      className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-xs"
                    />
                    <button className="rounded-md bg-[var(--accent-blue)] px-3.5 py-1.5 text-xs font-semibold text-white">
                      Post Reply
                    </button>
                  </form>
                </div>
              </div>
            ) : (
              <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center text-sm text-[var(--text-muted)]">
                Select a discussion thread to view answers.
              </div>
            )}
          </section>
        </div>
      )}

      {askOpen && (
        <div role="presentation" className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4">
          <form
            role="dialog"
            aria-modal="true"
            onSubmit={(e) => void handleAsk(e)}
            className="w-full max-w-lg space-y-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6"
          >
            <div className="flex justify-between">
              <h2 className="text-lg font-semibold">Ask QuantLoom Community</h2>
              <button type="button" onClick={() => setAskOpen(false)} aria-label="Close">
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
              Tags (comma separated)
              <input
                name="tags"
                defaultValue="backtesting, strategies"
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-xs"
              />
            </label>
            <label className="grid gap-1 text-xs">
              Question Details
              <textarea
                name="body"
                required
                rows={4}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
              />
            </label>
            <button className="w-full rounded-md bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-white">
              Publish Question
            </button>
          </form>
        </div>
      )}
    </div>
  )
}
