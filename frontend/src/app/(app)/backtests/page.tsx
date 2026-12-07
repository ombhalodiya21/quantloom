'use client'

import Link from 'next/link'
import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  ArrowDownUp,
  Download,
  Eye,
  FileSpreadsheet,
  FileText,
  GitCompare,
  Link2,
  Pencil,
  Search,
  Trash2,
  X,
} from 'lucide-react'
import { TopNav } from '@/components/TopNav'
import { useTheme } from '@/components/ThemeProvider'
import { TearSheetView, detailToRunResponse } from '@/components/ide/TearSheetView'
import {
  deleteBacktestRun,
  downloadBacktestReport,
  downloadBacktestTradesCsv,
  fetchBacktestHistory,
  fetchBacktestRun,
  fetchProjectBacktests,
  fetchProjects,
  shareBacktestRun,
  updateBacktestRun,
} from '@/lib/api'
import type { BacktestRunDetail, BacktestRunSummary, ManagedProject } from '@/lib/types'

export default function BacktestsHistoryPage() {
  const { theme } = useTheme()
  const [runs, setRuns] = useState<BacktestRunSummary[]>([])
  const [projects, setProjects] = useState<ManagedProject[]>([])
  const [projectFilter, setProjectFilter] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [symbolFilter, setSymbolFilter] = useState('')
  const [sortBy, setSortBy] = useState<'created_at' | 'sharpe' | 'max_drawdown'>('created_at')
  const [order, setOrder] = useState<'asc' | 'desc'>('desc')
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [exportBusyId, setExportBusyId] = useState<string | null>(null)

  const [editingRun, setEditingRun] = useState<BacktestRunSummary | null>(null)
  const [editName, setEditName] = useState('')
  const [editNotes, setEditNotes] = useState('')

  const [inspectDetail, setInspectDetail] = useState<BacktestRunDetail | null>(null)
  const [inspectLoading, setInspectLoading] = useState(false)

  useEffect(() => {
    void fetchProjects()
      .then((list) => setProjects(list))
      .catch(() => undefined)
  }, [])

  const loadRuns = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const items = projectFilter
        ? await fetchProjectBacktests(projectFilter, 100)
        : await fetchBacktestHistory({
            search: search.trim() || undefined,
            symbol: symbolFilter.trim() || undefined,
            sort_by: sortBy,
            order,
            limit: 100,
          })
      setRuns(items)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load backtest history.')
    } finally {
      setLoading(false)
    }
  }, [order, projectFilter, search, sortBy, symbolFilter])

  useEffect(() => {
    void loadRuns()
  }, [loadRuns])

  const symbols = useMemo(() => Array.from(new Set(runs.map((r) => r.symbol))).sort(), [runs])

  const displayedRuns = useMemo(() => {
    if (!projectFilter) return runs
    const q = search.trim().toLowerCase()
    return runs.filter((r) => {
      if (symbolFilter && r.symbol !== symbolFilter) return false
      if (!q) return true
      return (
        r.symbol.toLowerCase().includes(q) ||
        (r.name || '').toLowerCase().includes(q) ||
        r.id.toLowerCase().includes(q)
      )
    })
  }, [projectFilter, runs, search, symbolFilter])

  function toggleSelection(runId: string) {
    setSelectedIds((prev) => {
      if (prev.includes(runId)) return prev.filter((id) => id !== runId)
      if (prev.length >= 5) return [...prev.slice(1), runId]
      return [...prev, runId]
    })
  }

  async function handleExport(runId: string, format: 'html' | 'pdf' | 'csv') {
    setExportBusyId(`${runId}:${format}`)
    setError(null)
    try {
      if (format === 'csv') {
        await downloadBacktestTradesCsv(runId)
      } else {
        await downloadBacktestReport(runId, format, format === 'pdf' ? 'print' : theme)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to export report.')
    } finally {
      setExportBusyId(null)
    }
  }

  async function handleInspectRun(runId: string) {
    setInspectLoading(true)
    setError(null)
    try {
      const detail = await fetchBacktestRun(runId)
      setInspectDetail(detail)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load run tear sheet.')
    } finally {
      setInspectLoading(false)
    }
  }

  async function handleSaveEdit(e: React.FormEvent) {
    e.preventDefault()
    if (!editingRun) return
    try {
      const updated = await updateBacktestRun(editingRun.id, {
        name: editName.trim() || `${editingRun.symbol} (${editingRun.timeframe})`,
        notes: editNotes,
      })
      setRuns((prev) => prev.map((r) => (r.id === updated.id ? updated : r)))
      setEditingRun(null)
      setNotice(`Updated "${updated.name || updated.symbol}".`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update backtest.')
    }
  }

  async function handleShareToggle(run: BacktestRunSummary) {
    try {
      const res = await shareBacktestRun(run.id, !run.is_shared)
      setRuns((prev) =>
        prev.map((r) =>
          r.id === run.id ? { ...r, is_shared: res.is_shared, share_token: res.share_token } : r,
        ),
      )
      if (res.share_token) {
        const shareUrl = `${window.location.origin}/share/backtest/${res.share_token}`
        void navigator.clipboard?.writeText(shareUrl).catch(() => {})
        setNotice(`Copied public share link: ${shareUrl}`)
      } else {
        setNotice('Revoked backtest share link.')
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to toggle share link.')
    }
  }

  async function handleDelete(run: BacktestRunSummary) {
    if (!window.confirm(`Delete backtest "${run.name || run.id.slice(0, 8)}"?`)) return
    try {
      await deleteBacktestRun(run.id)
      setRuns((prev) => prev.filter((r) => r.id !== run.id))
      setSelectedIds((prev) => prev.filter((id) => id !== run.id))
      setNotice('Backtest run deleted.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delete failed.')
    }
  }

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <TopNav activeWorkspaceSection="backtests" environment="backtest" />

      <main className="mx-auto max-w-[1440px] space-y-5 px-4 py-6 sm:px-8">
        <header className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-emerald)]">
              Quantitative Audit Archive
            </p>
            <h1 className="mt-1 text-2xl font-semibold">Backtest History &amp; Reports</h1>
            <p className="mt-1 text-sm text-[var(--text-muted)]">
              Rename runs, manage Markdown notes, share read-only tear sheets, export CSV/PDF/HTML reports, and compare equity curves.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/projects"
              className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 text-xs font-medium hover:border-[var(--accent-blue)]"
            >
              Projects
            </Link>
            <Link
              href={
                selectedIds.length >= 2
                  ? `/backtests/compare?ids=${encodeURIComponent(selectedIds.join(','))}`
                  : '/backtests/compare'
              }
              aria-disabled={selectedIds.length < 2}
              className={`inline-flex items-center gap-1.5 rounded-md px-3.5 py-2 text-xs font-semibold transition ${
                selectedIds.length >= 2
                  ? 'bg-[var(--accent-blue)] text-[var(--text-on-accent)] hover:opacity-90'
                  : 'border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-muted)]'
              }`}
            >
              <GitCompare className="h-3.5 w-3.5" />
              Compare Selected ({selectedIds.length}/5)
            </Link>
          </div>
        </header>

        <section className="flex flex-wrap items-center gap-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
          <label className="relative min-w-56 flex-1">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[var(--text-muted)]" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search by run name, ID, symbol, or commission model..."
              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] py-1.5 pl-9 pr-3 text-xs text-[var(--text-primary)] focus:border-[var(--accent-blue)] focus:outline-none"
            />
          </label>

          <select
            aria-label="Filter by project"
            value={projectFilter}
            onChange={(e) => setProjectFilter(e.target.value)}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs"
          >
            <option value="">All projects</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                Project: {p.name}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by symbol"
            value={symbolFilter}
            onChange={(e) => setSymbolFilter(e.target.value)}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs"
          >
            <option value="">All symbols</option>
            {symbols.map((sym) => (
              <option key={sym} value={sym}>
                {sym}
              </option>
            ))}
          </select>

          <select
            aria-label="Sort backtests"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as 'created_at' | 'sharpe' | 'max_drawdown')}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs"
          >
            <option value="created_at">Sort: Timestamp</option>
            <option value="sharpe">Sort: Sharpe Ratio</option>
            <option value="max_drawdown">Sort: Max Drawdown</option>
          </select>

          <button
            type="button"
            onClick={() => setOrder((prev) => (prev === 'desc' ? 'asc' : 'desc'))}
            className="inline-flex items-center gap-1.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium hover:border-[var(--accent-blue)]"
          >
            <ArrowDownUp className="h-3.5 w-3.5" />
            {order === 'desc' ? 'Descending' : 'Ascending'}
          </button>
        </section>

        {notice && (
          <div className="flex items-center justify-between rounded-lg border border-[var(--accent-cyan)]/40 bg-[var(--bg-surface)] px-4 py-2.5 text-xs text-[var(--accent-cyan)]">
            <span>{notice}</span>
            <button type="button" onClick={() => setNotice(null)}>
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        {error && (
          <div className="rounded-lg border border-[var(--accent-amber)] bg-[var(--bg-surface)] px-4 py-3 text-xs text-[var(--accent-amber)]">
            {error}
          </div>
        )}

        <section className="overflow-x-auto rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
          <table className="w-full min-w-[960px] border-collapse text-left text-xs">
            <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
              <tr>
                <th className="px-3 py-2.5">Compare</th>
                <th className="px-3 py-2.5">Run / Symbol</th>
                <th className="px-3 py-2.5 text-right">Return %</th>
                <th className="px-3 py-2.5 text-right">Sharpe / DSR</th>
                <th className="px-3 py-2.5 text-right">Max DD %</th>
                <th className="px-3 py-2.5 text-right">Win / Trades</th>
                <th className="px-3 py-2.5">Created</th>
                <th className="px-3 py-2.5 text-right">Actions &amp; Reports</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {loading ? (
                <tr>
                  <td colSpan={8} className="px-4 py-8 text-center text-[var(--text-muted)]">
                    Loading backtest runs…
                  </td>
                </tr>
              ) : displayedRuns.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-8 text-center text-[var(--text-muted)]">
                    No persisted backtests found yet. Run a strategy backtest in the Lab to record history.
                  </td>
                </tr>
              ) : (
                displayedRuns.map((run) => {
                  const selected = selectedIds.includes(run.id)
                  const ret = typeof run.total_return_pct === 'number' ? run.total_return_pct : null
                  return (
                    <tr
                      key={run.id}
                      className={`transition hover:bg-[var(--bg-elevated)] ${
                        selected ? 'bg-[color-mix(in_srgb,var(--accent-blue)_8%,transparent)]' : ''
                      }`}
                    >
                      <td className="px-3 py-2.5">
                        <input
                          type="checkbox"
                          checked={selected}
                          onChange={() => toggleSelection(run.id)}
                          aria-label={`Select run ${run.id}`}
                        />
                      </td>
                      <td className="px-3 py-2.5">
                        <div className="font-semibold text-[var(--text-primary)]">
                          {run.name || `${run.symbol} (${run.timeframe})`}
                        </div>
                        <div className="font-mono text-[10px] tabular-nums text-[var(--text-muted)]">
                          {run.symbol} · {run.timeframe} · {run.id.slice(0, 8)}
                          {run.is_shared && ' · SHARED'}
                        </div>
                      </td>
                      <td
                        className={`px-3 py-2.5 text-right font-mono font-semibold tabular-nums ${
                          ret !== null && ret >= 0
                            ? 'text-[var(--accent-emerald)]'
                            : 'text-[var(--accent-crimson)]'
                        }`}
                      >
                        {ret !== null ? `${ret >= 0 ? '+' : ''}${ret.toFixed(2)}%` : '—'}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono tabular-nums">
                        {typeof run.sharpe === 'number' ? run.sharpe.toFixed(2) : '—'}{' '}
                        {typeof run.dsr_score === 'number' && (
                          <span className="text-[10px] text-[var(--accent-cyan)]">
                            ({(run.dsr_score * 100).toFixed(0)}%)
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono tabular-nums text-[var(--accent-crimson)]">
                        {typeof run.max_drawdown === 'number' ? `${run.max_drawdown.toFixed(2)}%` : '—'}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono tabular-nums">
                        {typeof run.win_rate_pct === 'number' ? `${run.win_rate_pct.toFixed(1)}%` : '—'} / {run.total_trades}
                      </td>
                      <td className="px-3 py-2.5 font-mono text-[11px] tabular-nums text-[var(--text-muted)]">
                        {new Date(run.created_at).toLocaleString()}
                      </td>
                      <td className="px-3 py-2.5 text-right">
                        <div className="inline-flex flex-wrap items-center justify-end gap-1">
                          <button
                            type="button"
                            onClick={() => void handleInspectRun(run.id)}
                            title="Inspect Tear Sheet"
                            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-[11px] hover:border-[var(--accent-cyan)]"
                          >
                            <Eye className="h-3 w-3" /> View
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setEditingRun(run)
                              setEditName(run.name || `${run.symbol} (${run.timeframe})`)
                              setEditNotes(run.notes || '')
                            }}
                            title="Rename & Notes"
                            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-1 hover:border-[var(--accent-blue)]"
                          >
                            <Pencil className="h-3 w-3" />
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleShareToggle(run)}
                            title={run.is_shared ? 'Revoke share link' : 'Share read-only tear sheet'}
                            className={`rounded border px-1.5 py-1 ${
                              run.is_shared
                                ? 'border-[var(--accent-cyan)] text-[var(--accent-cyan)]'
                                : 'border-[var(--border-subtle)] bg-[var(--bg-canvas)]'
                            }`}
                          >
                            <Link2 className="h-3 w-3" />
                          </button>
                          <button
                            type="button"
                            disabled={exportBusyId !== null}
                            onClick={() => void handleExport(run.id, 'csv')}
                            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-[11px]"
                          >
                            <FileSpreadsheet className="h-3 w-3" /> CSV
                          </button>
                          <button
                            type="button"
                            disabled={exportBusyId !== null}
                            onClick={() => void handleExport(run.id, 'html')}
                            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-[11px]"
                          >
                            <Download className="h-3 w-3" /> HTML
                          </button>
                          <button
                            type="button"
                            disabled={exportBusyId !== null}
                            onClick={() => void handleExport(run.id, 'pdf')}
                            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-[11px]"
                          >
                            <FileText className="h-3 w-3" /> PDF
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleDelete(run)}
                            title="Delete backtest"
                            className="rounded border border-rose-500/35 p-1 text-rose-400 hover:bg-rose-500/10"
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  )
                })
              )}
            </tbody>
          </table>
        </section>
      </main>

      {/* Edit Name & Notes Modal */}
      {editingRun && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs">
          <form
            onSubmit={handleSaveEdit}
            className="w-full max-w-md space-y-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-6 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h2 className="font-heading text-base font-semibold">Edit Backtest Run</h2>
              <button type="button" onClick={() => setEditingRun(null)}>
                <X className="h-4 w-4 text-[var(--text-muted)]" />
              </button>
            </div>
            <label className="block text-xs">
              <span className="text-[var(--text-muted)]">Run Name</span>
              <input
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
                required
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
              />
            </label>
            <label className="block text-xs">
              <span className="text-[var(--text-muted)]">Research Notes (Markdown)</span>
              <textarea
                value={editNotes}
                onChange={(e) => setEditNotes(e.target.value)}
                rows={4}
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 font-mono text-xs"
              />
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setEditingRun(null)}
                className="rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs"
              >
                Cancel
              </button>
              <button type="submit" className="rounded bg-[var(--accent-blue)] px-4 py-1.5 text-xs font-semibold text-white">
                Save
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Inspect Full Tear Sheet Modal */}
      {(inspectDetail || inspectLoading) && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-xs">
          <div className="flex max-h-[92vh] w-full max-w-6xl flex-col overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] shadow-2xl">
            <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-5 py-3">
              <h2 className="font-heading text-sm font-semibold">
                {inspectDetail?.name || 'Backtest Tear Sheet'}
              </h2>
              <button type="button" onClick={() => setInspectDetail(null)}>
                <X className="h-4 w-4 text-[var(--text-muted)]" />
              </button>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto p-4">
              <TearSheetView
                result={inspectDetail ? detailToRunResponse(inspectDetail) : null}
                loading={inspectLoading}
                error={null}
                initialName={inspectDetail?.name || ''}
                initialNotes={inspectDetail?.notes || ''}
                initialShareToken={inspectDetail?.share_token || null}
              />
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
