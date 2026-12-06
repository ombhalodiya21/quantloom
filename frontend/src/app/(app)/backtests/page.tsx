'use client'

import Link from 'next/link'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { ArrowDownUp, Download, FileText, GitCompare, Search } from 'lucide-react'
import { TopNav } from '@/components/TopNav'
import { useTheme } from '@/components/ThemeProvider'
import { downloadBacktestReport, fetchBacktestHistory } from '@/lib/api'
import type { BacktestRunSummary } from '@/lib/types'

export default function BacktestsHistoryPage() {
  const { theme } = useTheme()
  const [runs, setRuns] = useState<BacktestRunSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [symbolFilter, setSymbolFilter] = useState('')
  const [sortBy, setSortBy] = useState<'created_at' | 'sharpe' | 'max_drawdown'>('created_at')
  const [order, setOrder] = useState<'asc' | 'desc'>('desc')
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [exportBusyId, setExportBusyId] = useState<string | null>(null)

  const loadRuns = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const items = await fetchBacktestHistory({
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
  }, [order, search, sortBy, symbolFilter])

  useEffect(() => {
    void loadRuns()
  }, [loadRuns])

  const symbols = useMemo(
    () => Array.from(new Set(runs.map((r) => r.symbol))).sort(),
    [runs],
  )

  function toggleSelection(runId: string) {
    setSelectedIds((prev) => {
      if (prev.includes(runId)) return prev.filter((id) => id !== runId)
      if (prev.length >= 5) return [...prev.slice(1), runId]
      return [...prev, runId]
    })
  }

  async function handleExport(runId: string, format: 'html' | 'pdf') {
    setExportBusyId(`${runId}:${format}`)
    setError(null)
    try {
      await downloadBacktestReport(runId, format, format === 'pdf' ? 'print' : theme)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to export report.')
    } finally {
      setExportBusyId(null)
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
            <h1 className="mt-1 text-2xl font-semibold">Backtest History & Reports</h1>
            <p className="mt-1 text-sm text-[var(--text-muted)]">
              Inspect deterministic runs, export self-contained A4/HTML tear sheets, and compare up to 5 equity curves.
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
              placeholder="Search by run ID, symbol, or commission model..."
              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] py-1.5 pl-9 pr-3 text-xs text-[var(--text-primary)] focus:border-[var(--accent-blue)] focus:outline-none"
            />
          </label>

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

        {error && (
          <div className="rounded-lg border border-[var(--accent-amber)] bg-[var(--bg-surface)] px-4 py-3 text-xs text-[var(--accent-amber)]">
            {error}
          </div>
        )}

        <section className="overflow-x-auto rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
          <table className="w-full min-w-[820px] border-collapse text-left text-xs">
            <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
              <tr>
                <th className="px-3 py-2.5">Compare</th>
                <th className="px-3 py-2.5">Symbol / TF</th>
                <th className="px-3 py-2.5">Commission Model</th>
                <th className="px-3 py-2.5 text-right">Return %</th>
                <th className="px-3 py-2.5 text-right">Sharpe</th>
                <th className="px-3 py-2.5 text-right">Max DD %</th>
                <th className="px-3 py-2.5 text-right">Win Rate</th>
                <th className="px-3 py-2.5 text-right">Trades</th>
                <th className="px-3 py-2.5">Created</th>
                <th className="px-3 py-2.5 text-right">Reports</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {loading ? (
                <tr>
                  <td colSpan={10} className="px-4 py-8 text-center text-[var(--text-muted)]">
                    Loading backtest runs…
                  </td>
                </tr>
              ) : runs.length === 0 ? (
                <tr>
                  <td colSpan={10} className="px-4 py-8 text-center text-[var(--text-muted)]">
                    No persisted backtests found yet. Run a strategy backtest in the Lab to record history.
                  </td>
                </tr>
              ) : (
                runs.map((run) => {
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
                          {run.symbol}{' '}
                          <span className="font-mono text-[10px] text-[var(--text-muted)]">
                            {run.timeframe}
                          </span>
                        </div>
                        <div className="font-mono text-[10px] tabular-nums text-[var(--text-muted)]">
                          {run.id.slice(0, 8)}
                        </div>
                      </td>
                      <td className="px-3 py-2.5 font-mono text-[11px] text-[var(--text-muted)]">
                        {run.commission_model}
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
                        {typeof run.sharpe === 'number' ? run.sharpe.toFixed(2) : '—'}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono tabular-nums text-[var(--accent-crimson)]">
                        {typeof run.max_drawdown === 'number' ? `${run.max_drawdown.toFixed(2)}%` : '—'}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono tabular-nums">
                        {typeof run.win_rate_pct === 'number' ? `${run.win_rate_pct.toFixed(1)}%` : '—'}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono tabular-nums">
                        {run.total_trades}
                      </td>
                      <td className="px-3 py-2.5 font-mono text-[11px] tabular-nums text-[var(--text-muted)]">
                        {new Date(run.created_at).toLocaleString()}
                      </td>
                      <td className="px-3 py-2.5 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            disabled={exportBusyId !== null}
                            onClick={() => void handleExport(run.id, 'html')}
                            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-[11px] font-medium hover:border-[var(--accent-blue)] disabled:opacity-50"
                          >
                            <Download className="h-3 w-3" />
                            HTML
                          </button>
                          <button
                            type="button"
                            disabled={exportBusyId !== null}
                            onClick={() => void handleExport(run.id, 'pdf')}
                            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-[11px] font-medium hover:border-[var(--accent-emerald)] disabled:opacity-50"
                          >
                            <FileText className="h-3 w-3" />
                            PDF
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
    </div>
  )
}
