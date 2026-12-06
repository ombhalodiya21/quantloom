'use client'

import Link from 'next/link'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { BookOpen, Code2, Plus, Rocket, Search, Trash2 } from 'lucide-react'
import { TopNav } from '@/components/TopNav'
import {
  createPipelineIdea,
  deletePipelineIdea,
  fetchPipelineIdeas,
  spawnIdeaWorkspace,
  updatePipelineIdea,
} from '@/lib/api'
import type {
  PriorityLevel,
  ProjectMarketPreset,
  ResearchIdea,
  ResearchStage,
} from '@/lib/types'

const STAGES: Array<{ id: ResearchStage; label: string }> = [
  { id: 'IDEATION', label: 'Ideation' },
  { id: 'RESEARCH', label: 'Research' },
  { id: 'BACKTESTING', label: 'Backtesting' },
  { id: 'VALIDATION', label: '4-Gate Validation' },
  { id: 'PAPER', label: 'Paper Trading' },
  { id: 'LIVE', label: 'Live Capital' },
  { id: 'ARCHIVED', label: 'Archived' },
]

const ASSET_CLASSES: Array<{ id: 'ALL' | ProjectMarketPreset; label: string }> = [
  { id: 'ALL', label: 'All Markets' },
  { id: 'CRYPTO', label: 'Crypto' },
  { id: 'INDIA_NSE_NFO', label: 'India NSE / F&O' },
  { id: 'US_EQUITIES', label: 'US Equities' },
]

export default function ResearchPipelinePage() {
  const [ideas, setIdeas] = useState<ResearchIdea[]>([])
  const [assetFilter, setAssetFilter] = useState<'ALL' | ProjectMarketPreset>('ALL')
  const [search, setSearch] = useState('')
  const [modalOpen, setModalOpen] = useState(false)
  const [spawningId, setSpawningId] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const loadIdeas = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const rows = await fetchPipelineIdeas({
        asset_class: assetFilter === 'ALL' ? undefined : assetFilter,
        search: search.trim() || undefined,
      })
      setIdeas(rows)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load research pipeline.')
    } finally {
      setLoading(false)
    }
  }, [assetFilter, search])

  useEffect(() => {
    void loadIdeas()
  }, [loadIdeas])

  const groupedByStage = useMemo(() => {
    const map: Record<ResearchStage, ResearchIdea[]> = {
      IDEATION: [],
      RESEARCH: [],
      BACKTESTING: [],
      VALIDATION: [],
      PAPER: [],
      LIVE: [],
      ARCHIVED: [],
    }
    for (const idea of ideas) {
      map[idea.stage]?.push(idea)
    }
    return map
  }, [ideas])

  async function handleCreate(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const fd = new FormData(e.currentTarget)
    try {
      await createPipelineIdea({
        title: String(fd.get('title') || ''),
        hypothesis: String(fd.get('hypothesis') || ''),
        asset_class: String(fd.get('asset_class') || 'CRYPTO') as ProjectMarketPreset,
        priority: String(fd.get('priority') || 'MEDIUM') as PriorityLevel,
        stage: String(fd.get('stage') || 'IDEATION') as ResearchStage,
      })
      setModalOpen(false)
      await loadIdeas()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create research idea.')
    }
  }

  async function handleStageMove(idea: ResearchIdea, stage: ResearchStage) {
    try {
      const updated = await updatePipelineIdea(idea.id, { stage })
      setIdeas((prev) => prev.map((row) => (row.id === idea.id ? updated : row)))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to move idea stage.')
    }
  }

  async function handleSpawn(ideaId: string) {
    setSpawningId(ideaId)
    setError(null)
    try {
      const res = await spawnIdeaWorkspace(ideaId)
      setIdeas((prev) => prev.map((row) => (row.id === ideaId ? res.idea : row)))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign in first to spawn Project & Notebook.')
    } finally {
      setSpawningId(null)
    }
  }

  async function handleDelete(ideaId: string) {
    try {
      await deletePipelineIdea(ideaId)
      setIdeas((prev) => prev.filter((row) => row.id !== ideaId))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete research idea.')
    }
  }

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <TopNav activeWorkspaceSection="pipeline" environment="backtest" />

      <main className="mx-auto max-w-[1600px] space-y-5 px-4 py-6 sm:px-6">
        <header className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-emerald)]">
              Quant Desk Kanban
            </p>
            <h1 className="mt-1 text-2xl font-semibold">Parallel Research Pipeline</h1>
            <p className="mt-1 text-sm text-[var(--text-muted)]">
              Track concurrent alpha hypotheses from ideation to 4-gate validation, notebook research, and live execution.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setModalOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-[var(--text-on-accent)] hover:opacity-90"
          >
            <Plus className="h-3.5 w-3.5" />
            New Hypothesis
          </button>
        </header>

        <section className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
          <div className="flex flex-wrap gap-1.5">
            {ASSET_CLASSES.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setAssetFilter(item.id)}
                className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                  assetFilter === item.id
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
              placeholder="Search hypotheses..."
              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] py-1.5 pl-8 pr-3 text-xs focus:border-[var(--accent-blue)] focus:outline-none"
            />
          </label>
        </section>

        {error && (
          <div className="rounded-lg border border-[var(--accent-amber)] bg-[var(--bg-surface)] px-4 py-2.5 text-xs text-[var(--accent-amber)]">
            {error}
          </div>
        )}

        {loading ? (
          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center text-sm text-[var(--text-muted)]">
            Loading research pipeline…
          </div>
        ) : (
          <section className="flex gap-4 overflow-x-auto pb-4">
            {STAGES.map((stage) => {
              const columnIdeas = groupedByStage[stage.id] || []
              return (
                <div
                  key={stage.id}
                  className="flex w-72 shrink-0 flex-col rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]"
                >
                  <div className="flex items-center justify-between border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-2.5">
                    <span className="font-mono text-[11px] font-semibold uppercase tracking-wider">
                      {stage.label}
                    </span>
                    <span className="rounded-full border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-0.5 font-mono text-[10px] tabular-nums text-[var(--text-muted)]">
                      {columnIdeas.length}
                    </span>
                  </div>

                  <div className="flex-1 space-y-3 p-2.5">
                    {columnIdeas.length === 0 ? (
                      <div className="rounded border border-dashed border-[var(--border-subtle)] p-4 text-center text-[11px] text-[var(--text-muted)]">
                        No ideas
                      </div>
                    ) : (
                      columnIdeas.map((idea) => (
                        <article
                          key={idea.id}
                          className="space-y-2.5 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-1">
                            <span className="rounded border border-[var(--border-subtle)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--accent-blue)]">
                              {idea.asset_class}
                            </span>
                            <span className="font-mono text-[10px] uppercase text-[var(--text-muted)]">
                              {idea.priority}
                            </span>
                          </div>

                          <div>
                            <h2 className="text-sm font-semibold leading-snug">{idea.title}</h2>
                            {idea.hypothesis && (
                              <p className="mt-1 line-clamp-3 text-xs text-[var(--text-muted)]">
                                {idea.hypothesis}
                              </p>
                            )}
                          </div>

                          <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px] tabular-nums">
                            {idea.scorecard_verdict && (
                              <span
                                className={`rounded px-1.5 py-0.5 font-semibold ${
                                  idea.scorecard_verdict === 'PAPER-READY'
                                    ? 'bg-[color-mix(in_srgb,var(--accent-emerald)_18%,transparent)] text-[var(--accent-emerald)]'
                                    : 'bg-[color-mix(in_srgb,var(--accent-crimson)_18%,transparent)] text-[var(--accent-crimson)]'
                                }`}
                              >
                                {idea.scorecard_verdict}
                              </span>
                            )}
                            {typeof idea.latest_sharpe === 'number' && (
                              <span className="rounded bg-[var(--bg-surface)] px-1.5 py-0.5">
                                SR {idea.latest_sharpe.toFixed(2)}
                              </span>
                            )}
                            {typeof idea.latest_max_drawdown === 'number' && (
                              <span className="rounded bg-[var(--bg-surface)] px-1.5 py-0.5 text-[var(--accent-crimson)]">
                                DD {idea.latest_max_drawdown.toFixed(2)}%
                              </span>
                            )}
                          </div>

                          <div className="flex items-center gap-1.5">
                            <select
                              aria-label={`Move ${idea.title} stage`}
                              value={idea.stage}
                              onChange={(e) => void handleStageMove(idea, e.target.value as ResearchStage)}
                              className="flex-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px]"
                            >
                              {STAGES.map((opt) => (
                                <option key={opt.id} value={opt.id}>
                                  {opt.label}
                                </option>
                              ))}
                            </select>
                            <button
                              type="button"
                              onClick={() => void handleDelete(idea.id)}
                              aria-label={`Delete ${idea.title}`}
                              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-1 text-[var(--accent-crimson)]"
                            >
                              <Trash2 className="h-3 w-3" />
                            </button>
                          </div>

                          <div className="flex flex-wrap gap-1.5 border-t border-[var(--border-subtle)] pt-2">
                            {idea.project_id ? (
                              <>
                                <Link
                                  href={`/lab/${idea.project_id}`}
                                  className="inline-flex flex-1 items-center justify-center gap-1 rounded bg-[var(--accent-blue)] px-2 py-1 text-[11px] font-semibold text-white"
                                >
                                  <Code2 className="h-3 w-3" />
                                  Lab
                                </Link>
                                <Link
                                  href={`/research/${idea.project_id}`}
                                  className="inline-flex flex-1 items-center justify-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] font-medium hover:border-[var(--accent-emerald)]"
                                >
                                  <BookOpen className="h-3 w-3" />
                                  Notebook
                                </Link>
                              </>
                            ) : (
                              <button
                                type="button"
                                disabled={spawningId === idea.id}
                                onClick={() => void handleSpawn(idea.id)}
                                className="inline-flex w-full items-center justify-center gap-1 rounded border border-[var(--accent-emerald)] bg-[color-mix(in_srgb,var(--accent-emerald)_12%,transparent)] px-2.5 py-1.5 text-[11px] font-semibold text-[var(--accent-emerald)] hover:opacity-90 disabled:opacity-50"
                              >
                                <Rocket className="h-3 w-3" />
                                {spawningId === idea.id ? 'Spawning…' : 'Spawn Project & Notebook'}
                              </button>
                            )}
                          </div>
                        </article>
                      ))
                    )}
                  </div>
                </div>
              )
            })}
          </section>
        )}
      </main>

      {modalOpen && (
        <div role="presentation" className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4">
          <form
            role="dialog"
            aria-modal="true"
            aria-labelledby="new-idea-heading"
            onSubmit={(e) => void handleCreate(e)}
            className="w-full max-w-lg space-y-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6"
          >
            <div className="flex items-center justify-between">
              <h2 id="new-idea-heading" className="text-lg font-semibold">
                New Research Hypothesis
              </h2>
              <button type="button" onClick={() => setModalOpen(false)} aria-label="Close">
                ×
              </button>
            </div>
            <label className="grid gap-1 text-xs">
              Title
              <input
                name="title"
                required
                maxLength={160}
                placeholder="BTC Funding Basis Mean Reversion"
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
              />
            </label>
            <label className="grid gap-1 text-xs">
              Hypothesis
              <textarea
                name="hypothesis"
                rows={3}
                maxLength={4000}
                placeholder="Explain expected market edge, regime filter, and failure conditions..."
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
              />
            </label>
            <div className="grid grid-cols-3 gap-2 text-xs">
              <label className="grid gap-1">
                Asset Class
                <select
                  name="asset_class"
                  defaultValue="CRYPTO"
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-2"
                >
                  <option value="CRYPTO">Crypto</option>
                  <option value="INDIA_NSE_NFO">India NSE/F&O</option>
                  <option value="US_EQUITIES">US Equities</option>
                </select>
              </label>
              <label className="grid gap-1">
                Stage
                <select
                  name="stage"
                  defaultValue="IDEATION"
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-2"
                >
                  {STAGES.map((st) => (
                    <option key={st.id} value={st.id}>
                      {st.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="grid gap-1">
                Priority
                <select
                  name="priority"
                  defaultValue="MEDIUM"
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-2"
                >
                  <option value="LOW">LOW</option>
                  <option value="MEDIUM">MEDIUM</option>
                  <option value="HIGH">HIGH</option>
                  <option value="CRITICAL">CRITICAL</option>
                </select>
              </label>
            </div>
            <button className="w-full rounded-md bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-white">
              Add to Pipeline
            </button>
          </form>
        </div>
      )}
    </div>
  )
}
