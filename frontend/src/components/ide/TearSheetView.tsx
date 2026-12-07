'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AreaSeries,
  ColorType,
  LineSeries,
  createChart,
  type UTCTimestamp,
} from 'lightweight-charts'
import {
  BarChart3,
  Camera,
  Copy,
  Download,
  FileSpreadsheet,
  FileText,
  Link2,
  Save,
  ShieldAlert,
  TrendingDown,
  TrendingUp,
} from 'lucide-react'
import {
  downloadBacktestReport,
  downloadBacktestTradesCsv,
  fetchBacktestRun,
  shareBacktestRun,
  updateBacktestRun,
} from '@/lib/api'
import type {
  BacktestAnalyticsPayload,
  BacktestRunDetail,
  BacktestRunResponse,
  BenchmarkOverlayPoint,
  CurvePoint,
  RollingSharpePoint,
} from '@/lib/types'
import { OptionsDsrPanel } from '../quant/OptionsDsrPanel'
import { useTheme } from '../ThemeProvider'

interface TearSheetViewProps {
  result: BacktestRunResponse | null
  loading: boolean
  error: string | null
  compact?: boolean
  readOnly?: boolean
  initialNotes?: string
  initialName?: string
  initialShareToken?: string | null
  onShareSnapshot?: () => void
}

type TearTab =
  | 'overview'
  | 'rolling'
  | 'heatmap'
  | 'trades'
  | 'orders'
  | 'logs'
  | 'notes'

const BENCHMARK_OPTIONS = ['BTCUSDT', 'NIFTY50', 'BANKNIFTY', 'SPY'] as const

function formatEpochUtc(ts: number): string {
  return new Date(ts * 1000).toISOString().replace('T', ' ').slice(0, 16)
}

function readCssColor(varName: string, fallback: string): string {
  if (typeof window === 'undefined') return fallback
  const value = getComputedStyle(document.documentElement).getPropertyValue(varName).trim()
  return value || fallback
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

    const chart = createChart(el, {
      layout: {
        background: { type: ColorType.Solid, color: readCssColor('--bg-canvas', '#0d1117') },
        textColor: readCssColor('--text-muted', '#8a94a6'),
        fontFamily: 'JetBrains Mono, ui-monospace, monospace',
        attributionLogo: true,
      },
      grid: {
        vertLines: { color: readCssColor('--bg-elevated', '#161b22') },
        horzLines: { color: readCssColor('--bg-elevated', '#161b22') },
      },
      rightPriceScale: { borderColor: readCssColor('--border-subtle', '#1e242d') },
      timeScale: { borderColor: readCssColor('--border-subtle', '#1e242d'), timeVisible: true },
      autoSize: true,
    })

    const series = chart.addSeries(AreaSeries, {
      lineColor,
      topColor: topFillColor,
      bottomColor: bottomFillColor,
      lineWidth: 2,
      priceFormat:
        suffix === '%'
          ? { type: 'custom', formatter: (price: number) => `${price.toFixed(2)}%` }
          : { type: 'price', precision: 2, minMove: 0.01 },
    })

    series.setData(points.map((pt) => ({ time: pt.timestamp as UTCTimestamp, value: pt.value })))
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
      <div className="mb-1 flex items-center justify-between font-mono text-[11px]">
        <span className="font-semibold text-[var(--ql-text)]">{title}</span>
        {points.length > 0 && (
          <span className="tabular-nums" style={{ color: lineColor }}>
            {points[points.length - 1].value.toLocaleString(undefined, { maximumFractionDigits: 2 })}
            {suffix}
          </span>
        )}
      </div>
      <div ref={containerRef} className={`${heightClass} w-full`} />
    </div>
  )
}

function BenchmarkOverlayChart({
  series,
  benchmarkLabel,
  heightClass,
}: {
  series: BenchmarkOverlayPoint[]
  benchmarkLabel: string
  heightClass: string
}) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const { theme } = useTheme()

  useEffect(() => {
    const el = containerRef.current
    if (!el || series.length < 2) return

    const chart = createChart(el, {
      layout: {
        background: { type: ColorType.Solid, color: readCssColor('--bg-canvas', '#0d1117') },
        textColor: readCssColor('--text-muted', '#8a94a6'),
        fontFamily: 'JetBrains Mono, ui-monospace, monospace',
        attributionLogo: true,
      },
      grid: {
        vertLines: { color: readCssColor('--bg-elevated', '#161b22') },
        horzLines: { color: readCssColor('--bg-elevated', '#161b22') },
      },
      rightPriceScale: { borderColor: readCssColor('--border-subtle', '#1e242d') },
      timeScale: { borderColor: readCssColor('--border-subtle', '#1e242d'), timeVisible: true },
      autoSize: true,
    })

    const stratLine = chart.addSeries(LineSeries, {
      color: readCssColor('--accent-cyan', '#06b6d4'),
      lineWidth: 2,
      title: 'Strategy (B100)',
    })
    stratLine.setData(series.map((p) => ({ time: p.timestamp as UTCTimestamp, value: p.strategy })))

    const benchLine = chart.addSeries(LineSeries, {
      color: readCssColor('--accent-blue', '#2563eb'),
      lineWidth: 2,
      lineStyle: 2,
      title: benchmarkLabel,
    })
    benchLine.setData(series.map((p) => ({ time: p.timestamp as UTCTimestamp, value: p.benchmark })))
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
  }, [benchmarkLabel, series, theme])

  return <div ref={containerRef} className={`${heightClass} w-full`} />
}

function RollingSharpeChart({
  points,
  heightClass,
}: {
  points: RollingSharpePoint[]
  heightClass: string
}) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const { theme } = useTheme()

  useEffect(() => {
    const el = containerRef.current
    const valid = points.filter((p) => p.sharpe_30d !== null)
    if (!el || valid.length < 2) return

    const chart = createChart(el, {
      layout: {
        background: { type: ColorType.Solid, color: readCssColor('--bg-canvas', '#0d1117') },
        textColor: readCssColor('--text-muted', '#8a94a6'),
        fontFamily: 'JetBrains Mono, ui-monospace, monospace',
        attributionLogo: true,
      },
      grid: {
        vertLines: { color: readCssColor('--bg-elevated', '#161b22') },
        horzLines: { color: readCssColor('--bg-elevated', '#161b22') },
      },
      rightPriceScale: { borderColor: readCssColor('--border-subtle', '#1e242d') },
      timeScale: { borderColor: readCssColor('--border-subtle', '#1e242d'), timeVisible: true },
      autoSize: true,
    })

    const line30 = chart.addSeries(LineSeries, {
      color: readCssColor('--accent-cyan', '#06b6d4'),
      lineWidth: 2,
      title: 'Rolling 30',
    })
    line30.setData(
      valid.map((p) => ({ time: p.timestamp as UTCTimestamp, value: Number(p.sharpe_30d ?? 0) })),
    )

    const valid60 = points.filter((p) => p.sharpe_60d !== null)
    if (valid60.length >= 2) {
      const line60 = chart.addSeries(LineSeries, {
        color: readCssColor('--accent-blue', '#2563eb'),
        lineWidth: 2,
        title: 'Rolling 60',
      })
      line60.setData(
        valid60.map((p) => ({ time: p.timestamp as UTCTimestamp, value: Number(p.sharpe_60d ?? 0) })),
      )
    }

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
  }, [points, theme])

  return (
    <div className="flex flex-col rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] p-2">
      <div className="mb-1 flex items-center justify-between font-mono text-[11px]">
        <span className="font-semibold text-[var(--ql-text)]">Rolling Sharpe (30 / 60 Bars)</span>
        <span className="text-[var(--ql-muted)]">Annualized</span>
      </div>
      <div ref={containerRef} className={`${heightClass} w-full`} />
    </div>
  )
}

export function detailToRunResponse(detail: BacktestRunDetail): BacktestRunResponse {
  const m = detail.metrics || {}
  const initCap = Number(m.initial_capital ?? 100000)
  const finalEq = Number(m.final_equity ?? initCap)
  return {
    run_id: detail.id,
    symbol: detail.symbol,
    timeframe: (detail.timeframe || '1h') as BacktestRunResponse['timeframe'],
    provider: 'persisted',
    fallback: false,
    commission_model: (detail.commission_model || 'binance_spot') as BacktestRunResponse['commission_model'],
    slippage_bps: Number((detail.params?.slippage_bps as number | undefined) ?? 5),
    metrics: {
      initial_capital: initCap,
      final_equity: finalEq,
      net_profit: Number(m.net_profit ?? finalEq - initCap),
      total_return_pct: Number(m.total_return_pct ?? detail.total_return_pct ?? 0),
      cagr_pct: Number(m.cagr_pct ?? 0),
      sharpe_ratio: Number(m.sharpe_ratio ?? detail.sharpe ?? 0),
      sortino_ratio: Number(m.sortino_ratio ?? 0),
      max_drawdown_pct: Number(m.max_drawdown_pct ?? detail.max_drawdown ?? 0),
      win_rate_pct: Number(m.win_rate_pct ?? detail.win_rate_pct ?? 0),
      profit_factor: Number(m.profit_factor ?? detail.profit_factor ?? 0),
      total_trades: Number(m.total_trades ?? detail.total_trades ?? 0),
      total_fills: Number(m.total_fills ?? detail.orders?.length ?? 0),
      total_commission: Number(m.total_commission ?? 0),
      deflated_sharpe_ratio:
        typeof m.deflated_sharpe_ratio === 'number'
          ? m.deflated_sharpe_ratio
          : (detail.dsr_score ?? undefined),
      n_trials: typeof m.n_trials === 'number' ? m.n_trials : 1,
    },
    equity_curve: detail.equity_curve,
    drawdown_series: detail.drawdown_series,
    trades: detail.trades,
    fills: detail.orders ?? [],
    logs: detail.logs,
    bars: [],
    analytics: {
      name: detail.name,
      benchmark_symbol: detail.benchmark_symbol || 'BTCUSDT',
      drawdown: detail.drawdown_series,
      rolling_sharpe: detail.rolling_sharpe ?? [],
      monthly_returns: detail.monthly_returns ?? [],
      monthly_matrix: detail.monthly_matrix ?? { years: [], rows: [] },
      benchmark_overlay: detail.benchmark_overlay ?? {
        benchmark_symbol: detail.benchmark_symbol || 'BTCUSDT',
        strategy_return_pct: 0,
        benchmark_return_pct: 0,
        excess_return_pct: 0,
        alpha_pct: 0,
        beta: 0,
        information_ratio: 0,
        series: [],
      },
      overfit: detail.overfit ?? {
        dsr_score: detail.dsr_score ?? 0.5,
        dsr_p_value: 0.5,
        expected_max_sharpe_sr0: 0,
        annualized_sharpe: 0,
        pbo_score: detail.pbo_score ?? 0.5,
        risk_label: 'MODERATE',
        passes_95: false,
        skewness: 0,
        kurtosis: 3,
        n_trials: 1,
        sample_size: detail.equity_curve.length,
      },
      tax_breakdown: detail.tax_breakdown,
    },
  }
}

export function TearSheetView({
  result,
  loading,
  error,
  compact = false,
  readOnly = false,
  initialNotes = '',
  initialName = '',
  initialShareToken = null,
  onShareSnapshot,
}: TearSheetViewProps) {
  const { theme } = useTheme()
  const [activeTab, setActiveTab] = useState<TearTab>('overview')
  const [exportingFormat, setExportingFormat] = useState<'html' | 'pdf' | 'csv' | null>(null)
  const [exportError, setExportError] = useState<string | null>(null)
  const [copiedOgLink, setCopiedOgLink] = useState(false)

  const [overrideAnalytics, setOverrideAnalytics] = useState<BacktestAnalyticsPayload | null>(null)
  const [selectedBenchmark, setSelectedBenchmark] = useState<string>('BTCUSDT')
  const [tradeOutcomeFilter, setTradeOutcomeFilter] = useState<'all' | 'win' | 'loss'>('all')
  const [tradeSymbolFilter, setTradeSymbolFilter] = useState('')

  const [runName, setRunName] = useState(initialName)
  const [notes, setNotes] = useState(initialNotes)
  const [savingNotes, setSavingNotes] = useState(false)
  const [notesNotice, setNotesNotice] = useState('')
  const [shareToken, setShareToken] = useState<string | null>(initialShareToken)
  const [shareBusy, setShareBusy] = useState(false)

  useEffect(() => {
    setOverrideAnalytics(null)
    if (result?.analytics?.benchmark_symbol) {
      setSelectedBenchmark(result.analytics.benchmark_symbol)
    }
    setRunName(initialName || result?.analytics?.name || (result ? `${result.symbol} (${result.timeframe})` : ''))
    setNotes(initialNotes)
    setShareToken(initialShareToken)
  }, [initialName, initialNotes, initialShareToken, result])

  const analytics = overrideAnalytics ?? result?.analytics ?? null

  const filteredTrades = useMemo(() => {
    if (!result) return []
    return result.trades.filter((tr) => {
      if (tradeSymbolFilter.trim() && !tr.symbol.toLowerCase().includes(tradeSymbolFilter.trim().toLowerCase())) {
        return false
      }
      if (tradeOutcomeFilter === 'win' && tr.net_pnl <= 0) return false
      if (tradeOutcomeFilter === 'loss' && tr.net_pnl >= 0) return false
      return true
    })
  }, [result, tradeOutcomeFilter, tradeSymbolFilter])

  if (loading) {
    return (
      <div className="space-y-3 p-1">
        <div className="font-mono text-xs text-[var(--ql-muted)]">
          Running sandboxed event-driven replay (t -&gt; t+1 execution)...
        </div>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-8">
          {Array.from({ length: 8 }).map((_, idx) => (
            <div key={idx} className="h-12 animate-pulse rounded border border-[var(--ql-border)] bg-[var(--ql-bg)]" />
          ))}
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
  const overfit = analytics?.overfit
  const benchOverlay = analytics?.benchmark_overlay

  const handleBenchmarkChange = async (nextBench: string) => {
    setSelectedBenchmark(nextBench)
    if (!result.run_id || readOnly) return
    try {
      const detail = await fetchBacktestRun(result.run_id, nextBench)
      setOverrideAnalytics(detailToRunResponse(detail).analytics ?? null)
    } catch {
      // Keep current overlay cleanly if offline
    }
  }

  const handleToggleShare = async () => {
    if (!result.run_id || readOnly) return
    setShareBusy(true)
    setExportError(null)
    try {
      const res = await shareBacktestRun(result.run_id, !shareToken)
      setShareToken(res.share_token)
      if (res.share_token) {
        const shareUrl = `${window.location.origin}/share/backtest/${res.share_token}`
        void navigator.clipboard?.writeText(shareUrl).catch(() => {})
        setNotesNotice(`Copied share link: ${shareUrl}`)
      }
    } catch (err) {
      setExportError(err instanceof Error ? err.message : 'Unable to share backtest.')
    } finally {
      setShareBusy(false)
    }
  }

  const handleSaveNotes = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!result.run_id || readOnly) return
    setSavingNotes(true)
    setNotesNotice('')
    try {
      await updateBacktestRun(result.run_id, {
        name: runName.trim() || `${result.symbol} (${result.timeframe})`,
        notes,
        benchmark_symbol: selectedBenchmark,
      })
      setNotesNotice('Saved name, benchmark & research notes.')
    } catch (err) {
      setNotesNotice(err instanceof Error ? err.message : 'Save failed.')
    } finally {
      setSavingNotes(false)
    }
  }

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
      value: `-${Math.abs(metrics.max_drawdown_pct).toFixed(2)}%`,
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
      label: 'Alpha / Beta',
      value: benchOverlay
        ? `${benchOverlay.alpha_pct >= 0 ? '+' : ''}${benchOverlay.alpha_pct.toFixed(1)}% / ${benchOverlay.beta.toFixed(2)}`
        : '—',
      accent: 'text-[var(--ql-text)]',
    },
  ]

  const ogQuery = new URLSearchParams({
    title: `${result.symbol} Strategy`,
    symbol: result.symbol,
    sharpe: metrics.sharpe_ratio.toFixed(2),
    dsr: (overfit?.dsr_score ?? metrics.deflated_sharpe_ratio ?? result.dsr?.deflated_sharpe_ratio ?? 0).toFixed(2),
    winRate: metrics.win_rate_pct.toFixed(1),
    drawdown: (-Math.abs(metrics.max_drawdown_pct)).toFixed(1),
    mode: 'backtest',
  }).toString()

  const riskBadgeClass =
    overfit?.risk_label === 'LOW OVERFIT RISK'
      ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-400'
      : overfit?.risk_label === 'HIGH OVERFIT RISK'
        ? 'border-rose-500/40 bg-rose-500/15 text-rose-400'
        : 'border-amber-500/40 bg-amber-500/15 text-[var(--accent-amber)]'

  return (
    <div className="space-y-3">
      {/* Header Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-[var(--ql-muted)]">
        <div className="flex items-center gap-2">
          {returnPositive ? (
            <TrendingUp className="h-3.5 w-3.5 text-[var(--accent-cyan)]" />
          ) : (
            <TrendingDown className="h-3.5 w-3.5 text-[var(--accent-amber)]" />
          )}
          <span className="font-semibold text-[var(--ql-text)]">
            {runName || `${result.symbol} (${result.timeframe})`}
          </span>
          <span className="tabular-nums">
            • {metrics.initial_capital.toLocaleString()} -&gt; {metrics.final_equity.toLocaleString()}
          </span>
          {overfit && (
            <span className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[10px] font-semibold ${riskBadgeClass}`}>
              <ShieldAlert className="h-3 w-3" />
              {overfit.risk_label} (DSR {(overfit.dsr_score * 100).toFixed(0)}%)
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {!readOnly && result.run_id && (
            <>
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
                {exportingFormat === 'pdf' ? 'Preparing…' : 'Download PDF Report'}
              </button>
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
                className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] font-medium text-[var(--text-primary)]"
              >
                <Download className="h-3 w-3" />
                HTML
              </button>
              <button
                type="button"
                disabled={shareBusy}
                onClick={() => void handleToggleShare()}
                className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] font-medium text-[var(--text-primary)] hover:border-[var(--accent-cyan)]"
              >
                <Link2 className="h-3 w-3 text-[var(--accent-cyan)]" />
                <span>{shareToken ? 'Revoke Share Link' : 'Share Link'}</span>
              </button>
            </>
          )}
          {onShareSnapshot && (
            <button
              type="button"
              onClick={onShareSnapshot}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] font-medium text-[var(--text-primary)]"
            >
              <Camera className="h-3 w-3" />
              Snapshot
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
            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-[11px] font-medium text-[var(--text-primary)]"
          >
            <Copy className="h-3 w-3 text-[var(--accent-cyan)]" />
            <span>{copiedOgLink ? 'Copied OG Card' : 'OG Card'}</span>
          </button>
        </div>
      </div>

      {exportError && (
        <p className="rounded border border-[var(--accent-amber)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-[11px] text-[var(--accent-amber)]">
          {exportError}
        </p>
      )}
      {shareToken && (
        <div className="flex items-center justify-between rounded border border-[var(--accent-cyan)]/40 bg-[var(--bg-surface)] px-3 py-1.5 font-mono text-[11px]">
          <span className="truncate text-[var(--accent-cyan)]">
            Public Tear Sheet: /share/backtest/{shareToken}
          </span>
          <button
            type="button"
            onClick={() => {
              const u = `${window.location.origin}/share/backtest/${shareToken}`
              void navigator.clipboard?.writeText(u).catch(() => {})
            }}
            className="ml-2 shrink-0 rounded bg-[var(--accent-blue)] px-2 py-0.5 text-[10px] font-semibold text-white"
          >
            Copy URL
          </button>
        </div>
      )}

      {/* KPI Strip */}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-8">
        {kpiCards.map((card) => (
          <div key={card.label} className="rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5">
            <div className="text-[10px] font-medium uppercase tracking-wider text-[var(--ql-muted)]">
              {card.label}
            </div>
            <div className={`mt-0.5 font-mono text-sm font-semibold tabular-nums ${card.accent}`}>
              {card.value}
            </div>
          </div>
        ))}
      </div>

      {/* Phase 3 Tab Bar */}
      <div className="flex flex-wrap items-center gap-1 border-b border-[var(--ql-border)] pb-1.5 font-mono text-[11px]">
        {(
          [
            { id: 'overview', label: 'Overview & Benchmark' },
            { id: 'rolling', label: 'Rolling Sharpe & Drawdown' },
            { id: 'heatmap', label: 'Monthly Heatmap' },
            { id: 'trades', label: `Trades (${result.trades.length})` },
            { id: 'orders', label: `Orders (${result.fills.length})` },
            { id: 'logs', label: `Logs (${result.logs.length})` },
            { id: 'notes', label: 'Notes' },
          ] as Array<{ id: TearTab; label: string }>
        ).map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setActiveTab(tab.id)}
            className={`rounded px-2.5 py-1 transition ${
              activeTab === tab.id
                ? 'bg-[var(--accent-blue)] font-semibold text-white'
                : 'border border-[var(--ql-border)] bg-[var(--ql-bg)] text-[var(--ql-muted)] hover:text-[var(--ql-text)]'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Tab Content */}
      {activeTab === 'overview' && (
        <div className="space-y-3">
          <div className="rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] p-3">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px]">
              <div className="flex items-center gap-3">
                <span className="font-semibold text-[var(--ql-text)]">
                  Normalized Base-100 Equity vs Benchmark
                </span>
                {benchOverlay && (
                  <span className="tabular-nums text-[var(--ql-muted)]">
                    Excess: {benchOverlay.excess_return_pct >= 0 ? '+' : ''}
                    {benchOverlay.excess_return_pct.toFixed(2)}% • IR: {benchOverlay.information_ratio.toFixed(2)}
                  </span>
                )}
              </div>
              <select
                value={selectedBenchmark}
                disabled={readOnly}
                onChange={(e) => void handleBenchmarkChange(e.target.value)}
                aria-label="Benchmark overlay symbol"
                className="rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2 py-1 text-[11px] text-[var(--ql-text)]"
              >
                {BENCHMARK_OPTIONS.map((b) => (
                  <option key={b} value={b}>
                    Benchmark: {b}
                  </option>
                ))}
              </select>
            </div>
            {benchOverlay && benchOverlay.series.length >= 2 ? (
              <BenchmarkOverlayChart
                series={benchOverlay.series}
                benchmarkLabel={benchOverlay.benchmark_symbol}
                heightClass={compact ? 'h-44' : 'h-60'}
              />
            ) : (
              <CurvePanel
                title="Equity Curve"
                points={result.equity_curve}
                lineColor="var(--accent-cyan)"
                topFillColor="color-mix(in srgb, var(--accent-cyan) 28%, transparent)"
                bottomFillColor="color-mix(in srgb, var(--accent-cyan) 2%, transparent)"
                heightClass={compact ? 'h-44' : 'h-60'}
              />
            )}
          </div>

          {overfit && (
            <div className="rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] p-3 font-mono text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-[var(--ql-text)]">
                  Overfit &amp; Selection Bias Gauge (Bailey &amp; Lopez de Prado)
                </span>
                <span className={`rounded border px-2 py-0.5 text-[10px] font-semibold ${riskBadgeClass}`}>
                  {overfit.risk_label}
                </span>
              </div>
              <div className="mt-2 grid grid-cols-2 gap-2 text-[11px] sm:grid-cols-4">
                <div>
                  <span className="text-[var(--ql-muted)]">DSR Score: </span>
                  <strong className="tabular-nums text-[var(--accent-cyan)]">
                    {(overfit.dsr_score * 100).toFixed(1)}%
                  </strong>
                </div>
                <div>
                  <span className="text-[var(--ql-muted)]">PBO Estimate: </span>
                  <strong className="tabular-nums text-[var(--accent-amber)]">
                    {(overfit.pbo_score * 100).toFixed(1)}%
                  </strong>
                </div>
                <div>
                  <span className="text-[var(--ql-muted)]">SR0 Hurdle: </span>
                  <strong className="tabular-nums">{overfit.expected_max_sharpe_sr0.toFixed(3)}</strong>
                </div>
                <div>
                  <span className="text-[var(--ql-muted)]">Skew / Kurt: </span>
                  <strong className="tabular-nums">
                    {overfit.skewness.toFixed(2)} / {overfit.kurtosis.toFixed(2)}
                  </strong>
                </div>
              </div>
            </div>
          )}

          <OptionsDsrPanel
            symbol={result.symbol}
            initialDsr={result.dsr ?? null}
            equityCurve={result.equity_curve}
          />
        </div>
      )}

      {activeTab === 'rolling' && (
        <div className="grid gap-3 lg:grid-cols-2">
          <RollingSharpeChart
            points={analytics?.rolling_sharpe ?? []}
            heightClass={compact ? 'h-48' : 'h-64'}
          />
          <CurvePanel
            title="Underwater Drawdown (%)"
            points={result.drawdown_series}
            lineColor="var(--accent-amber)"
            topFillColor="color-mix(in srgb, var(--accent-amber) 28%, transparent)"
            bottomFillColor="color-mix(in srgb, var(--accent-amber) 2%, transparent)"
            suffix="%"
            heightClass={compact ? 'h-48' : 'h-64'}
          />
        </div>
      )}

      {activeTab === 'heatmap' && (
        <div className="overflow-x-auto rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] p-3">
          <h3 className="mb-2 font-mono text-xs font-semibold text-[var(--ql-text)]">
            Year × Month Returns Matrix (%)
          </h3>
          {(analytics?.monthly_matrix?.rows?.length ?? 0) === 0 ? (
            <p className="font-mono text-xs text-[var(--ql-muted)]">
              Not enough calendar months in this sample window.
            </p>
          ) : (
            <table className="w-full min-w-[680px] border-collapse font-mono text-[11px] tabular-nums">
              <thead>
                <tr className="border-b border-[var(--ql-border)] text-[var(--ql-muted)]">
                  <th className="py-1.5 text-left">Year</th>
                  {Array.from({ length: 12 }, (_, idx) => (
                    <th key={idx} className="px-1.5 py-1.5 text-right">
                      M{String(idx + 1).padStart(2, '0')}
                    </th>
                  ))}
                  <th className="px-1.5 py-1.5 text-right">YTD</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--ql-border)]">
                {analytics?.monthly_matrix.rows.map((row) => (
                  <tr key={row.year}>
                    <td className="py-1.5 font-semibold text-[var(--ql-text)]">{row.year}</td>
                    {Array.from({ length: 12 }, (_, idx) => {
                      const val = row.months[String(idx + 1)]
                      if (val === null || val === undefined) {
                        return (
                          <td key={idx} className="px-1.5 py-1.5 text-right text-[var(--ql-muted)]">
                            —
                          </td>
                        )
                      }
                      return (
                        <td
                          key={idx}
                          className={`px-1.5 py-1.5 text-right font-semibold ${
                            val >= 0 ? 'text-[var(--accent-cyan)]' : 'text-[var(--accent-amber)]'
                          }`}
                        >
                          {val >= 0 ? '+' : ''}
                          {val.toFixed(2)}%
                        </td>
                      )
                    })}
                    <td
                      className={`px-1.5 py-1.5 text-right font-bold ${
                        row.ytd_pct >= 0 ? 'text-[var(--accent-cyan)]' : 'text-[var(--accent-amber)]'
                      }`}
                    >
                      {row.ytd_pct >= 0 ? '+' : ''}
                      {row.ytd_pct.toFixed(2)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {activeTab === 'trades' && (
        <div className="rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] p-3">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <input
                value={tradeSymbolFilter}
                onChange={(e) => setTradeSymbolFilter(e.target.value)}
                placeholder="Filter symbol..."
                className="rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2.5 py-1 font-mono text-[11px]"
              />
              <select
                value={tradeOutcomeFilter}
                onChange={(e) => setTradeOutcomeFilter(e.target.value as 'all' | 'win' | 'loss')}
                className="rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2.5 py-1 font-mono text-[11px]"
              >
                <option value="all">All Trades</option>
                <option value="win">Winners Only</option>
                <option value="loss">Losers Only</option>
              </select>
            </div>
            {!readOnly && result.run_id && (
              <button
                type="button"
                disabled={exportingFormat !== null}
                onClick={async () => {
                  if (!result.run_id) return
                  setExportingFormat('csv')
                  try {
                    await downloadBacktestTradesCsv(result.run_id, {
                      symbol: tradeSymbolFilter || undefined,
                      outcome: tradeOutcomeFilter,
                    })
                  } catch (err) {
                    setExportError(err instanceof Error ? err.message : 'CSV export failed.')
                  } finally {
                    setExportingFormat(null)
                  }
                }}
                className="inline-flex items-center gap-1 rounded bg-[var(--accent-blue)] px-2.5 py-1 font-mono text-[11px] font-semibold text-white disabled:opacity-50"
              >
                <FileSpreadsheet className="h-3.5 w-3.5" />
                Export CSV
              </button>
            )}
          </div>

          <div className="max-h-60 overflow-auto font-mono text-[11px]">
            {filteredTrades.length === 0 ? (
              <p className="p-2 text-[var(--ql-muted)]">No matching round-trip trades.</p>
            ) : (
              <table className="w-full text-left tabular-nums">
                <thead className="border-b border-[var(--ql-border)] text-[var(--ql-muted)]">
                  <tr>
                    <th className="py-1 pr-2">#</th>
                    <th className="py-1 pr-2">Symbol</th>
                    <th className="py-1 pr-2">Side</th>
                    <th className="py-1 pr-2 text-right">Qty</th>
                    <th className="py-1 pr-2 text-right">Entry</th>
                    <th className="py-1 pr-2 text-right">Exit</th>
                    <th className="py-1 pr-2 text-right">Net P&amp;L</th>
                    <th className="py-1 text-right">Return %</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--ql-border)]">
                  {filteredTrades.map((tr) => (
                    <tr key={tr.trade_id}>
                      <td className="py-1 pr-2 text-[var(--ql-muted)]">{tr.trade_id}</td>
                      <td className="py-1 pr-2">{tr.symbol}</td>
                      <td className="py-1 pr-2">{tr.side}</td>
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
      )}

      {activeTab === 'orders' && (
        <div className="max-h-60 overflow-auto rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] p-3 font-mono text-[11px] tabular-nums">
          {result.fills.length === 0 ? (
            <p className="text-[var(--ql-muted)]">No order fills recorded in this run.</p>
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
                    <td className="py-1 pr-2 text-[var(--ql-muted)]">{formatEpochUtc(fill.timestamp)}</td>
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
          )}
        </div>
      )}

      {activeTab === 'logs' && (
        <div className="max-h-60 overflow-auto rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] p-3 font-mono text-[11px]">
          {result.logs.length === 0 ? (
            <p className="text-[var(--ql-muted)]">No strategy runtime log lines emitted.</p>
          ) : (
            <pre className="whitespace-pre-wrap text-[var(--ql-text)]">{result.logs.join('\n')}</pre>
          )}
        </div>
      )}

      {activeTab === 'notes' && (
        <form
          onSubmit={handleSaveNotes}
          className="space-y-3 rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] p-3 text-xs"
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block">
              <span className="font-mono text-[11px] text-[var(--ql-muted)]">Backtest Run Name</span>
              <input
                value={runName}
                disabled={readOnly || !result.run_id}
                onChange={(e) => setRunName(e.target.value)}
                className="mt-1 w-full rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2.5 py-1.5 text-[var(--ql-text)]"
              />
            </label>
            <div className="flex items-end">
              {!readOnly && result.run_id && (
                <button
                  type="submit"
                  disabled={savingNotes}
                  className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-blue)] px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
                >
                  <Save className="h-3.5 w-3.5" />
                  <span>{savingNotes ? 'Saving…' : 'Save Name & Notes'}</span>
                </button>
              )}
            </div>
          </div>
          <label className="block">
            <span className="font-mono text-[11px] text-[var(--ql-muted)]">Research Markdown Notes</span>
            <textarea
              value={notes}
              disabled={readOnly || !result.run_id}
              onChange={(e) => setNotes(e.target.value)}
              rows={5}
              placeholder="Document hypothesis, slippage sensitivity, and walk-forward observations..."
              className="mt-1 w-full rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] p-2.5 font-mono text-xs text-[var(--ql-text)]"
            />
          </label>
          {notesNotice && <p className="font-mono text-[11px] text-[var(--accent-cyan)]">{notesNotice}</p>}
        </form>
      )}
    </div>
  )
}
