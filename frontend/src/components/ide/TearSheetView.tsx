'use client'

import { useEffect, useRef, useState } from 'react'
import {
  AreaSeries,
  ColorType,
  createChart,
  type UTCTimestamp,
} from 'lightweight-charts'
import { BarChart3, Camera, Copy, Download, FileText, TrendingDown, TrendingUp } from 'lucide-react'
import { downloadBacktestReport } from '@/lib/api'
import type { BacktestRunResponse, CurvePoint } from '@/lib/types'
import { OptionsDsrPanel } from '../quant/OptionsDsrPanel'
import { useTheme } from '../ThemeProvider'

interface TearSheetViewProps {
  result: BacktestRunResponse | null
  loading: boolean
  error: string | null
  compact?: boolean
  onShareSnapshot?: () => void
}

function formatEpochUtc(ts: number): string {
  return new Date(ts * 1000).toISOString().replace('T', ' ').slice(0, 16)
}

function CurvePanel({
  title,
  points,
  lineColor,
  topFillColor,
  bottomFillColor,
  suffix = '',
  heightClass,
}: {
  title: string
  points: CurvePoint[]
  lineColor: string
  topFillColor: string
  bottomFillColor: string
  suffix?: string
  heightClass: string
}) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const { theme } = useTheme()

  useEffect(() => {
    const el = containerRef.current
    if (!el || points.length === 0) return

    const isDark = theme === 'dark'
    const chart = createChart(el, {
      layout: {
        background: { type: ColorType.Solid, color: isDark ? 'var(--bg-canvas)' : 'var(--bg-canvas)' },
        textColor: isDark ? 'var(--text-muted)' : 'var(--text-muted)',
        fontFamily: 'JetBrains Mono, ui-monospace, monospace',
        attributionLogo: true,
      },
      grid: {
        vertLines: { color: isDark ? 'var(--bg-elevated)' : 'var(--text-primary)' },
        horzLines: { color: isDark ? 'var(--bg-elevated)' : 'var(--text-primary)' },
      },
      rightPriceScale: {
        borderColor: isDark ? 'var(--border-subtle)' : 'var(--border-subtle)',
      },
      timeScale: {
        borderColor: isDark ? 'var(--border-subtle)' : 'var(--border-subtle)',
        timeVisible: true,
      },
      autoSize: true,
    })

    const series = chart.addSeries(AreaSeries, {
      lineColor,
      topColor: topFillColor,
      bottomColor: bottomFillColor,
      lineWidth: 2,
      priceFormat:
        suffix === '%'
          ? {
              type: 'custom',
              formatter: (price: number) => `${price.toFixed(2)}%`,
            }
          : {
              type: 'price',
              precision: 2,
              minMove: 0.01,
            },
    })

    series.setData(
      points.map((pt) => ({
        time: pt.timestamp as UTCTimestamp,
        value: pt.value,
      }))
    )
    chart.timeScale().fitContent()

    const observer = new ResizeObserver(() => {
      if (el.clientWidth > 0 && el.clientHeight > 0) {
        chart.applyOptions({ width: el.clientWidth, height: el.clientHeight })
      }
    })
    observer.observe(el)

    return () => {
      observer.disconnect()
      chart.remove()
    }
  }, [bottomFillColor, lineColor, points, suffix, theme, topFillColor])

  return (
    <div className="flex flex-col rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] p-2">
      <div className="mb-1 flex items-center justify-between text-[11px] font-mono">
        <span className="font-semibold text-[var(--ql-text)]">{title}</span>
        {points.length > 0 && (
          <span style={{ color: lineColor }}>
            {points[points.length - 1].value.toLocaleString(undefined, {
              maximumFractionDigits: 2,
            })}
            {suffix}
          </span>
        )}
      </div>
      <div ref={containerRef} className={`${heightClass} w-full`} />
    </div>
  )
}

export function TearSheetView({
  result,
  loading,
  error,
  compact = false,
  onShareSnapshot,
}: TearSheetViewProps) {
  const { theme } = useTheme()
  const [exportingFormat, setExportingFormat] = useState<'html' | 'pdf' | null>(null)
  const [exportError, setExportError] = useState<string | null>(null)
  const [copiedOgLink, setCopiedOgLink] = useState(false)
  const [tableMode, setTableMode] = useState<'fills' | 'trades'>('fills')

  if (loading) {
    return (
      <div className="space-y-3 p-1">
        <div className="font-mono text-xs text-[var(--ql-muted)]">
          Running sandboxed event-driven replay (t -&gt; t+1 execution)...
        </div>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-8">
          {Array.from({ length: 8 }).map((_, idx) => (
            <div
              key={idx}
              className="h-12 animate-pulse rounded border border-[var(--ql-border)] bg-[var(--ql-bg)]"
            />
          ))}
        </div>
        <div className="grid gap-3 lg:grid-cols-2">
          <div className="h-40 animate-pulse rounded border border-[var(--ql-border)] bg-[var(--ql-bg)]" />
          <div className="h-40 animate-pulse rounded border border-[var(--ql-border)] bg-[var(--ql-bg)]" />
        </div>
      </div>
    )
  }

  if (error) {
    return (
      <div className="rounded-md border border-[color-mix(in_srgb,var(--accent-amber)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)] p-3 font-mono text-xs text-[var(--accent-amber)]">
        <div className="font-semibold uppercase">Backtest Rejected</div>
        <pre className="mt-1.5 overflow-x-auto whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-[var(--ql-text)]">
          {error}
        </pre>
      </div>
    )
  }

  if (!result) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-1.5 text-center font-mono text-xs text-[var(--ql-muted)]">
        <BarChart3 className="h-5 w-5 text-[var(--accent-cyan)]" />
        <p>Configure symbol/parameters above and click Run Backtest to generate an institutional Tear Sheet.</p>
      </div>
    )
  }

  const { metrics } = result
  const returnPositive = metrics.total_return_pct >= 0

  const kpiCards = [
    {
      label: 'Total Return',
      value: `${metrics.total_return_pct >= 0 ? '+' : ''}${metrics.total_return_pct.toFixed(2)}%`,
      accent: returnPositive ? 'text-[var(--accent-cyan)]' : 'text-[var(--accent-amber)]',
    },
    {
      label: 'CAGR',
      value: `${metrics.cagr_pct >= 0 ? '+' : ''}${metrics.cagr_pct.toFixed(2)}%`,
      accent: metrics.cagr_pct >= 0 ? 'text-[var(--accent-cyan)]' : 'text-[var(--accent-amber)]',
    },
    {
      label: 'Sharpe (Ann.)',
      value: metrics.sharpe_ratio.toFixed(2),
      accent: metrics.sharpe_ratio >= 1 ? 'text-[var(--accent-cyan)]' : 'text-[var(--ql-text)]',
    },
    {
      label: 'Sortino',
      value: metrics.sortino_ratio.toFixed(2),
      accent: metrics.sortino_ratio >= 1 ? 'text-[var(--accent-cyan)]' : 'text-[var(--ql-text)]',
    },
    {
      label: 'Max Drawdown',
      value: `-${metrics.max_drawdown_pct.toFixed(2)}%`,
      accent: 'text-[var(--accent-amber)]',
    },
    {
      label: 'Win Rate',
      value: `${metrics.win_rate_pct.toFixed(1)}%`,
      accent: metrics.win_rate_pct >= 50 ? 'text-[var(--accent-cyan)]' : 'text-[var(--ql-text)]',
    },
    {
      label: 'Profit Factor',
      value: metrics.profit_factor.toFixed(2),
      accent: metrics.profit_factor >= 1.2 ? 'text-[var(--accent-cyan)]' : 'text-[var(--ql-text)]',
    },
    {
      label: 'Trades / Fees',
      value: `${metrics.total_trades} / ${metrics.total_commission.toFixed(2)}`,
      accent: 'text-[var(--ql-text)]',
    },
    ...(typeof metrics.deflated_sharpe_ratio === 'number'
      ? [
          {
            label: `DSR (N=${metrics.n_trials ?? 1})`,
            value: `${(metrics.deflated_sharpe_ratio * 100).toFixed(1)}%`,
            accent: metrics.dsr_passes_95
              ? 'text-[var(--accent-cyan)]'
              : 'text-[var(--accent-amber)]',
          },
        ]
      : []),
  ]

  const ogQuery = new URLSearchParams({
    title: `${result.symbol} Strategy`,
    symbol: result.symbol,
    sharpe: metrics.sharpe_ratio.toFixed(2),
    dsr: (metrics.deflated_sharpe_ratio ?? result.dsr?.deflated_sharpe_ratio ?? 0).toFixed(2),
    winRate: metrics.win_rate_pct.toFixed(1),
    drawdown: (-Math.abs(metrics.max_drawdown_pct)).toFixed(1),
    mode: 'backtest',
  }).toString()

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-[var(--ql-muted)]">
        <div className="flex items-center gap-2">
          {returnPositive ? (
            <TrendingUp className="h-3.5 w-3.5 text-[var(--accent-cyan)]" />
          ) : (
            <TrendingDown className="h-3.5 w-3.5 text-[var(--accent-amber)]" />
          )}
          <span className="font-semibold text-[var(--ql-text)]">
            {result.symbol} ({result.timeframe})
          </span>
          <span>
            • Equity {metrics.initial_capital.toLocaleString()} -&gt;{' '}
            {metrics.final_equity.toLocaleString()} ({metrics.net_profit >= 0 ? '+' : ''}
            {metrics.net_profit.toFixed(2)})
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="tabular-nums">
            Model: {result.commission_model} • Slip: {result.slippage_bps} bps • Fills: {metrics.total_fills}
          </span>
          {result.run_id && (
            <>
              <button
                type="button"
                disabled={exportingFormat !== null}
                onClick={async () => {
                  if (!result.run_id) return
                  setExportError(null)
                  setExportingFormat('html')
                  try {
                    await downloadBacktestReport(result.run_id, 'html', theme === 'dark' ? 'dark' : 'light')
                  } catch (err) {
                    setExportError(err instanceof Error ? err.message : 'HTML export failed.')
                  } finally {
                    setExportingFormat(null)
                  }
                }}
                className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] font-medium text-[var(--text-primary)] transition hover:border-[var(--accent-blue)] disabled:opacity-50"
              >
                <Download className="h-3 w-3" />
                {exportingFormat === 'html' ? 'Exporting…' : 'Export HTML'}
              </button>
              <button
                type="button"
                disabled={exportingFormat !== null}
                onClick={async () => {
                  if (!result.run_id) return
                  setExportError(null)
                  setExportingFormat('pdf')
                  try {
                    await downloadBacktestReport(result.run_id, 'pdf', 'print')
                  } catch (err) {
                    setExportError(err instanceof Error ? err.message : 'PDF export failed.')
                  } finally {
                    setExportingFormat(null)
                  }
                }}
                className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] font-medium text-[var(--text-primary)] transition hover:border-[var(--accent-emerald)] disabled:opacity-50"
              >
                <FileText className="h-3 w-3" />
                {exportingFormat === 'pdf' ? 'Preparing…' : 'Export PDF'}
              </button>
            </>
          )}
          {onShareSnapshot && (
            <button
              type="button"
              onClick={onShareSnapshot}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] font-medium text-[var(--text-primary)] transition hover:border-[var(--accent-blue)]"
            >
              <Camera className="h-3 w-3" />
              Share Snapshot
            </button>
          )}
          <button
            type="button"
            onClick={() => {
              const url = `${window.location.origin}/api/og?${ogQuery}`
              void navigator.clipboard?.writeText(url).catch(() => {})
              setCopiedOgLink(true)
              window.setTimeout(() => setCopiedOgLink(false), 2500)
            }}
            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] font-medium text-[var(--text-primary)] transition hover:border-[var(--accent-cyan)]"
          >
            <Copy className="h-3 w-3 text-[var(--accent-cyan)]" />
            <span>{copiedOgLink ? 'Copied Share Card Link' : 'Copy Share Card Link'}</span>
          </button>
        </div>
      </div>
      {exportError && (
        <p className="rounded border border-[var(--accent-amber)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-[11px] text-[var(--accent-amber)]">
          {exportError}
        </p>
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-9">
        {kpiCards.map((card) => (
          <div
            key={card.label}
            className="rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5"
          >
            <div className="text-[10px] font-medium uppercase tracking-wider text-[var(--ql-muted)]">
              {card.label}
            </div>
            <div className={`mt-0.5 font-mono text-sm font-semibold ${card.accent}`}>
              {card.value}
            </div>
          </div>
        ))}
      </div>

      {/* Equity Curve & Drawdown Charts */}
      <div className="grid gap-3 lg:grid-cols-2">
        <CurvePanel
          title="Equity Curve"
          points={result.equity_curve}
          lineColor="var(--accent-cyan)"
          topFillColor="color-mix(in srgb, var(--accent-cyan) 28%, transparent)"
          bottomFillColor="color-mix(in srgb, var(--accent-cyan) 2%, transparent)"
          heightClass={compact ? 'h-40' : 'h-56'}
        />
        <CurvePanel
          title="Drawdown (%)"
          points={result.drawdown_series}
          lineColor="var(--accent-amber)"
          topFillColor="color-mix(in srgb, var(--accent-amber) 28%, transparent)"
          bottomFillColor="color-mix(in srgb, var(--accent-amber) 2%, transparent)"
          suffix="%"
          heightClass={compact ? 'h-40' : 'h-56'}
        />
      </div>

      {/* Trade & Fill Tables */}
      <div className="rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)]">
        <div className="flex items-center justify-between border-b border-[var(--ql-border)] px-3 py-1.5 text-xs">
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => setTableMode('fills')}
              className={`rounded px-2 py-0.5 font-mono text-[11px] ${
                tableMode === 'fills'
                  ? 'bg-[var(--accent-blue)] text-[var(--text-on-accent)]'
                  : 'text-[var(--ql-muted)] hover:text-[var(--ql-text)]'
              }`}
            >
              Fill Log ({result.fills.length})
            </button>
            <button
              type="button"
              onClick={() => setTableMode('trades')}
              className={`rounded px-2 py-0.5 font-mono text-[11px] ${
                tableMode === 'trades'
                  ? 'bg-[var(--accent-blue)] text-[var(--text-on-accent)]'
                  : 'text-[var(--ql-muted)] hover:text-[var(--ql-text)]'
              }`}
            >
              Closed Trades ({result.trades.length})
            </button>
          </div>
          <span className="font-mono text-[10px] text-[var(--ql-muted)]">
            Zero Look-Ahead: t signals execute at t+1 open
          </span>
        </div>

        <div className="max-h-52 overflow-auto p-2 font-mono text-[11px]">
          {tableMode === 'fills' ? (
            result.fills.length === 0 ? (
              <p className="p-2 text-[var(--ql-muted)]">No fills executed in this backtest run.</p>
            ) : (
              <table className="w-full text-left">
                <thead className="border-b border-[var(--ql-border)] text-[var(--ql-muted)]">
                  <tr>
                    <th className="py-1 pr-2">Time (UTC)</th>
                    <th className="py-1 pr-2">Side</th>
                    <th className="py-1 pr-2">Type</th>
                    <th className="py-1 pr-2 text-right">Qty</th>
                    <th className="py-1 pr-2 text-right">Fill Price</th>
                    <th className="py-1 pr-2 text-right">Commission</th>
                    <th className="py-1 text-right">Slippage</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--ql-border)]">
                  {result.fills.map((fill) => (
                    <tr key={`${fill.order_id}-${fill.timestamp}`}>
                      <td className="py-1 pr-2 text-[var(--ql-muted)]">
                        {formatEpochUtc(fill.timestamp)}
                      </td>
                      <td
                        className={`py-1 pr-2 font-semibold ${
                          fill.side === 'BUY' ? 'text-[var(--accent-cyan)]' : 'text-[var(--accent-amber)]'
                        }`}
                      >
                        {fill.side}
                      </td>
                      <td className="py-1 pr-2">{fill.order_type}</td>
                      <td className="py-1 pr-2 text-right">{fill.qty.toFixed(4)}</td>
                      <td className="py-1 pr-2 text-right">{fill.price.toFixed(2)}</td>
                      <td className="py-1 pr-2 text-right">{fill.commission.toFixed(4)}</td>
                      <td className="py-1 text-right">{fill.slippage_cost.toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )
          ) : result.trades.length === 0 ? (
            <p className="p-2 text-[var(--ql-muted)]">No completed round-trip trades closed.</p>
          ) : (
            <table className="w-full text-left">
              <thead className="border-b border-[var(--ql-border)] text-[var(--ql-muted)]">
                <tr>
                  <th className="py-1 pr-2">#</th>
                  <th className="py-1 pr-2">Entry (UTC)</th>
                  <th className="py-1 pr-2">Exit (UTC)</th>
                  <th className="py-1 pr-2 text-right">Qty</th>
                  <th className="py-1 pr-2 text-right">Entry Px</th>
                  <th className="py-1 pr-2 text-right">Exit Px</th>
                  <th className="py-1 pr-2 text-right">Net P&amp;L</th>
                  <th className="py-1 text-right">Return %</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--ql-border)]">
                {result.trades.map((tr) => (
                  <tr key={tr.trade_id}>
                    <td className="py-1 pr-2 text-[var(--ql-muted)]">{tr.trade_id}</td>
                    <td className="py-1 pr-2 text-[var(--ql-muted)]">
                      {formatEpochUtc(tr.entry_time)}
                    </td>
                    <td className="py-1 pr-2 text-[var(--ql-muted)]">
                      {formatEpochUtc(tr.exit_time)}
                    </td>
                    <td className="py-1 pr-2 text-right">{tr.qty.toFixed(4)}</td>
                    <td className="py-1 pr-2 text-right">{tr.entry_price.toFixed(2)}</td>
                    <td className="py-1 pr-2 text-right">{tr.exit_price.toFixed(2)}</td>
                    <td
                      className={`py-1 pr-2 text-right font-semibold ${
                        tr.net_pnl >= 0 ? 'text-[var(--accent-cyan)]' : 'text-[var(--accent-amber)]'
                      }`}
                    >
                      {tr.net_pnl >= 0 ? '+' : ''}
                      {tr.net_pnl.toFixed(2)}
                    </td>
                    <td
                      className={`py-1 text-right font-semibold ${
                        tr.return_pct >= 0 ? 'text-[var(--accent-cyan)]' : 'text-[var(--accent-amber)]'
                      }`}
                    >
                      {tr.return_pct >= 0 ? '+' : ''}
                      {tr.return_pct.toFixed(2)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>

      <OptionsDsrPanel
        symbol={result.symbol}
        initialDsr={result.dsr ?? null}
        equityCurve={result.equity_curve}
      />
    </div>
  )
}
