'use client'

import Link from 'next/link'
import { useSearchParams } from 'next/navigation'
import { Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { ColorType, LineSeries, createChart, type UTCTimestamp } from 'lightweight-charts'
import { ArrowLeft, Award } from 'lucide-react'
import { TopNav } from '@/components/TopNav'
import { useTheme } from '@/components/ThemeProvider'
import { compareBacktestRuns, fetchBacktestHistory } from '@/lib/api'
import type { BacktestCompareResponse, BacktestRunSummary } from '@/lib/types'

const SERIES_TOKEN_VARS = [
  '--accent-blue',
  '--accent-emerald',
  '--accent-amber',
  '--accent-cyan',
  '--accent-crimson',
] as const

const METRIC_LABELS: Record<string, { label: string; suffix: string }> = {
  total_return_pct: { label: 'Total Return', suffix: '%' },
  sharpe_ratio: { label: 'Sharpe Ratio', suffix: '' },
  sortino_ratio: { label: 'Sortino Ratio', suffix: '' },
  calmar_ratio: { label: 'Calmar Ratio', suffix: '' },
  profit_factor: { label: 'Profit Factor', suffix: '' },
  win_rate_pct: { label: 'Win Rate', suffix: '%' },
  max_drawdown_pct: { label: 'Max Drawdown', suffix: '%' },
  net_profit: { label: 'Net Profit', suffix: '' },
}

function readCssColor(varName: string, fallback: string): string {
  if (typeof window === 'undefined') return fallback
  const value = getComputedStyle(document.documentElement).getPropertyValue(varName).trim()
  return value || fallback
}

function CompareViewInner() {
  const { theme } = useTheme()
  const searchParams = useSearchParams()
  const initialIds = useMemo(() => {
    const raw = searchParams.get('ids') || ''
    return raw
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
      .slice(0, 5)
  }, [searchParams])

  const [history, setHistory] = useState<BacktestRunSummary[]>([])
  const [selectedIds, setSelectedIds] = useState<string[]>(initialIds)
  const [comparison, setComparison] = useState<BacktestCompareResponse | null>(null)
  const [overlayMode, setOverlayMode] = useState<'equity' | 'drawdown'>('equity')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const chartHostRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    setSelectedIds(initialIds)
  }, [initialIds])

  useEffect(() => {
    void fetchBacktestHistory({ limit: 50 })
      .then((rows) => {
        setHistory(rows)
        if (initialIds.length < 2 && rows.length >= 2) {
          setSelectedIds((prev) => (prev.length >= 2 ? prev : rows.slice(0, 2).map((r) => r.id)))
        }
      })
      .catch(() => undefined)
  }, [initialIds.length])

  useEffect(() => {
    if (selectedIds.length < 2) {
      setComparison(null)
      return
    }
    let active = true
    setLoading(true)
    setError(null)
    void compareBacktestRuns(selectedIds)
      .then((data) => {
        if (active) setComparison(data)
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : 'Comparison failed.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [selectedIds])

  useEffect(() => {
    const host = chartHostRef.current
    if (!host || !comparison || comparison.series.length === 0) return

    const surfaceColor = readCssColor('--bg-surface', theme === 'dark' ? '#101318' : '#FFFFFF')
    const textMuted = readCssColor('--text-muted', theme === 'dark' ? '#8A94A6' : '#475569')
    const borderColor = readCssColor('--border-subtle', theme === 'dark' ? '#1E242D' : '#DCE2EA')

    const chart = createChart(host, {
      layout: {
        background: { type: ColorType.Solid, color: surfaceColor },
        textColor: textMuted,
      },
      grid: {
        vertLines: { color: borderColor },
        horzLines: { color: borderColor },
      },
      width: host.clientWidth,
      height: 320,
      timeScale: { borderColor, timeVisible: true },
      rightPriceScale: { borderColor },
    })

    const activeSeries =
      overlayMode === 'drawdown' && comparison.drawdowns?.length
        ? comparison.drawdowns
        : comparison.series

    activeSeries.forEach((item, idx) => {
      const tokenVar = SERIES_TOKEN_VARS[idx % SERIES_TOKEN_VARS.length]
      const color = readCssColor(tokenVar, '#3B82F6')
      const lineSeries = chart.addSeries(LineSeries, {
        color,
        lineWidth: 2,
        title: item.label,
      })
      lineSeries.setData(
        item.points.map((pt) => ({
          time: pt.timestamp as UTCTimestamp,
          value: pt.value,
        })),
      )
    })

    chart.timeScale().fitContent()
    const resizeObserver = new ResizeObserver(() => {
      if (host) chart.applyOptions({ width: host.clientWidth })
    })
    resizeObserver.observe(host)

    return () => {
      resizeObserver.disconnect()
      chart.remove()
    }
  }, [comparison, overlayMode, theme])

  function toggleId(runId: string) {
    setSelectedIds((prev) => {
      if (prev.includes(runId)) return prev.filter((id) => id !== runId)
      if (prev.length >= 5) return [...prev.slice(1), runId]
      return [...prev, runId]
    })
  }

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <TopNav activeWorkspaceSection="backtests" environment="backtest" />

      <main className="mx-auto max-w-[1440px] space-y-5 px-4 py-6 sm:px-8">
        <header className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <Link
              href="/backtests"
              className="inline-flex items-center gap-1 text-xs text-[var(--text-muted)] hover:text-[var(--accent-blue)]"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Back to Backtest History
            </Link>
            <h1 className="mt-1 text-2xl font-semibold">Normalized Multi-Run Comparison (Base-100)</h1>
            <p className="mt-1 text-sm text-[var(--text-muted)]">
              Aligned timestamps, overlaid indexed equity curves, and per-metric winner evaluation across 2–5 runs.
            </p>
          </div>
        </header>

        {history.length > 0 && (
          <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
              Select Runs to Compare ({selectedIds.length}/5)
            </h2>
            <div className="mt-2.5 flex flex-wrap gap-2">
              {history.slice(0, 12).map((item) => {
                const active = selectedIds.includes(item.id)
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => toggleId(item.id)}
                    className={`rounded border px-2.5 py-1.5 font-mono text-[11px] tabular-nums transition ${
                      active
                        ? 'border-[var(--accent-blue)] bg-[color-mix(in_srgb,var(--accent-blue)_14%,transparent)] text-[var(--text-primary)]'
                        : 'border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                    }`}
                  >
                    {item.symbol} • {item.id.slice(0, 6)} ({typeof item.sharpe === 'number' ? `SR ${item.sharpe.toFixed(2)}` : '—'})
                  </button>
                )
              })}
            </div>
          </section>
        )}

        {error && (
          <div className="rounded-lg border border-[var(--accent-amber)] bg-[var(--bg-surface)] px-4 py-3 text-xs text-[var(--accent-amber)]">
            {error}
          </div>
        )}

        {selectedIds.length < 2 ? (
          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-8 text-center text-sm text-[var(--text-muted)]">
            Select at least 2 backtest runs above to render normalized equity curve comparison.
          </div>
        ) : (
          <>
            <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <h2 className="text-sm font-semibold">
                    {overlayMode === 'drawdown'
                      ? 'Overlaid Underwater Drawdown (%)'
                      : 'Overlaid Base-100 Equity Curves'}
                  </h2>
                  <button
                    type="button"
                    onClick={() => setOverlayMode('equity')}
                    className={`rounded px-2 py-0.5 text-xs ${
                      overlayMode === 'equity'
                        ? 'bg-[var(--accent-blue)] text-white'
                        : 'border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)]'
                    }`}
                  >
                    Equity
                  </button>
                  <button
                    type="button"
                    onClick={() => setOverlayMode('drawdown')}
                    className={`rounded px-2 py-0.5 text-xs ${
                      overlayMode === 'drawdown'
                        ? 'bg-[var(--accent-amber)] text-slate-950 font-semibold'
                        : 'border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)]'
                    }`}
                  >
                    Drawdown Overlay
                  </button>
                </div>
                {comparison && (
                  <div className="flex flex-wrap gap-3 text-xs">
                    {comparison.series.map((s, idx) => (
                      <span key={s.run_id} className="inline-flex items-center gap-1.5 font-mono">
                        <span
                          className="h-2.5 w-2.5 rounded-full"
                          style={{
                            backgroundColor: `var(${SERIES_TOKEN_VARS[idx % SERIES_TOKEN_VARS.length]})`,
                          }}
                        />
                        {s.label}
                      </span>
                    ))}
                  </div>
                )}
              </div>
              {loading && !comparison ? (
                <div className="grid h-[320px] place-items-center text-xs text-[var(--text-muted)]">
                  Aligning equity curves…
                </div>
              ) : (
                <div ref={chartHostRef} className="w-full" />
              )}
            </section>

            {comparison && (
              <section className="overflow-x-auto rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
                <table className="w-full min-w-[720px] border-collapse text-left text-xs">
                  <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                    <tr>
                      <th className="px-4 py-3">Metric</th>
                      {comparison.runs.map((run, idx) => (
                        <th key={run.run_id} className="px-4 py-3 text-right">
                          <div>{run.symbol} ({run.run_id.slice(0, 6)})</div>
                          <div className="text-[9px] font-normal text-[var(--text-muted)]">
                            {idx === 0 ? 'Baseline' : `Delta vs #1`}
                          </div>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {comparison.deltas.map((row) => {
                      const spec = METRIC_LABELS[row.metric] || { label: row.metric, suffix: '' }
                      return (
                        <tr key={row.metric} className="hover:bg-[var(--bg-elevated)]">
                          <td className="px-4 py-3 font-medium text-[var(--text-primary)]">{spec.label}</td>
                          {comparison.runs.map((run, idx) => {
                            const cell = row.values[run.run_id]
                            const isWinner = row.winner_run_id === run.run_id
                            const delta = cell?.delta ?? 0
                            return (
                              <td
                                key={run.run_id}
                                className={`px-4 py-3 text-right font-mono tabular-nums ${
                                  isWinner
                                    ? 'bg-[color-mix(in_srgb,var(--accent-emerald)_10%,transparent)] font-semibold text-[var(--accent-emerald)]'
                                    : ''
                                }`}
                              >
                                <div className="inline-flex items-center justify-end gap-1.5">
                                  {isWinner && <Award className="h-3.5 w-3.5 text-[var(--accent-emerald)]" />}
                                  <span>
                                    {cell ? `${cell.value.toFixed(2)}${spec.suffix}` : '—'}
                                  </span>
                                </div>
                                {idx > 0 && cell && (
                                  <div
                                    className={`text-[10px] ${
                                      delta >= 0 ? 'text-[var(--accent-emerald)]' : 'text-[var(--accent-crimson)]'
                                    }`}
                                  >
                                    {delta >= 0 ? '+' : ''}
                                    {delta.toFixed(2)}
                                    {spec.suffix}
                                  </div>
                                )}
                              </td>
                            )
                          })}
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </section>
            )}
          </>
        )}
      </main>
    </div>
  )
}

export default function BacktestsComparePage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-[var(--bg-canvas)] p-8 text-sm text-[var(--text-muted)]">
          Loading comparison view…
        </div>
      }
    >
      <CompareViewInner />
    </Suspense>
  )
}
