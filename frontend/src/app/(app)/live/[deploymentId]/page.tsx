'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ColorType, LineSeries, createChart, type UTCTimestamp } from 'lightweight-charts'
import { AlertOctagon, ArrowLeft, Download, Search, ShieldAlert, Square } from 'lucide-react'
import { StepUpConfirmModal } from '@/components/StepUpConfirmModal'
import { TelemetryStatusBar } from '@/components/TelemetryStatusBar'
import { TopNav } from '@/components/TopNav'
import { useTheme } from '@/components/ThemeProvider'
import { WorkspaceLeftRail } from '@/components/WorkspaceLeftRail'
import { BracketOrderModal } from '@/components/trading/BracketOrderModal'
import { KpiSparkCard } from '@/components/ui/KpiSparkCard'
import { RiskLedPill } from '@/components/ui/RiskLedPill'
import { SlideOverDrawer } from '@/components/ui/SlideOverDrawer'
import {
  cancelLiveDeploymentOrder,
  fetchDeploymentLogs,
  fetchDeploymentVsExpectation,
  fetchLiveDeploymentOrders,
  fetchLiveDeploymentPortfolio,
  fetchLiveDeploymentRiskNews,
  fetchLiveDeploymentSummary,
  fetchPaperAccount,
  flattenAllPositions,
  getStrategyLogsWebSocketUrl,
  liquidateSupervisedDeployment,
  stopLiveStrategyRun,
  stopPaperStrategy,
  stopSupervisedDeployment,
  submitPaperOrder,
  triggerRiskKillSwitch,
} from '@/lib/api'
import { getThemeToken } from '@/lib/themePalette'
import type {
  DeploymentLogItem,
  DeploymentVsExpectationResponse,
  LiveDeploymentOrderRow,
  LiveDeploymentPortfolioResponse,
  LiveDeploymentRiskNewsResponse,
  LiveDeploymentSummaryDetail,
  PaperAccountSnapshot,
  PaperOrderCreateRequest,
  StepUpAction,
} from '@/lib/types'

type SuiteTab = 'stats' | 'orders' | 'portfolio' | 'risk' | 'logs'
type EquityWindow = '1D' | '1W' | '1M' | '3M' | 'YTD' | '1Y' | 'ALL'

export default function LiveDeploymentSuitePage() {
  const params = useParams<{ deploymentId: string }>()
  const deploymentId = String(params?.deploymentId || '')
  const { theme } = useTheme()

  const [tab, setTab] = useState<SuiteTab>('stats')
  const [windowRange, setWindowRange] = useState<EquityWindow>('ALL')
  const [summary, setSummary] = useState<LiveDeploymentSummaryDetail | null>(null)
  const [vsExpectation, setVsExpectation] = useState<DeploymentVsExpectationResponse | null>(null)
  const [orders, setOrders] = useState<LiveDeploymentOrderRow[]>([])
  const [portfolio, setPortfolio] = useState<LiveDeploymentPortfolioResponse | null>(null)
  const [riskNews, setRiskNews] = useState<LiveDeploymentRiskNewsResponse | null>(null)
  const [paperAcct, setPaperAcct] = useState<PaperAccountSnapshot | null>(null)
  const [logs, setLogs] = useState<string[]>([])
  const [logItems, setLogItems] = useState<DeploymentLogItem[]>([])
  const [logQuery, setLogQuery] = useState('')
  const [logLevel, setLogLevel] = useState('')
  const [bracketOpen, setBracketOpen] = useState(false)
  const [logsDrawerOpen, setLogsDrawerOpen] = useState(false)
  const [stepUpState, setStepUpState] = useState<{
    action: StepUpAction
    orderId?: string
    title: string
    desc: string
  } | null>(null)
  const [feedback, setFeedback] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const chartHostRef = useRef<HTMLDivElement | null>(null)

  const loadAll = useCallback(async () => {
    if (!deploymentId) return
    setLoading(true)
    setError(null)
    try {
      const [sum, ord, port, rn, exp, histLogs] = await Promise.all([
        fetchLiveDeploymentSummary(deploymentId),
        fetchLiveDeploymentOrders(deploymentId),
        fetchLiveDeploymentPortfolio(deploymentId),
        fetchLiveDeploymentRiskNews(deploymentId),
        fetchDeploymentVsExpectation(deploymentId).catch(() => null),
        fetchDeploymentLogs(deploymentId, { limit: 300 }).catch(() => []),
      ])
      setSummary(sum)
      setOrders(ord)
      setPortfolio(port)
      setRiskNews(rn)
      setVsExpectation(exp)
      setLogItems(histLogs)
      void fetchPaperAccount().then(setPaperAcct).catch(() => undefined)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load deployment telemetry.')
    } finally {
      setLoading(false)
    }
  }, [deploymentId])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  useEffect(() => {
    if (!deploymentId) return
    let ws: WebSocket | null = null
    try {
      ws = new WebSocket(getStrategyLogsWebSocketUrl(deploymentId))
      ws.onmessage = (evt) => {
        setLogs((prev) => [`[${new Date().toISOString()}] ${String(evt.data)}`, ...prev.slice(0, 150)])
      }
    } catch {
      // Offline/static fallback
    }
    return () => ws?.close()
  }, [deploymentId])

  const visibleCurve = useMemo(() => {
    const pts = summary?.equity_comparison ?? []
    if (windowRange === '1D') return pts.slice(-24)
    if (windowRange === '1W') return pts.slice(-40)
    return pts
  }, [summary, windowRange])

  useEffect(() => {
    const host = chartHostRef.current
    if (!host || visibleCurve.length === 0 || tab !== 'stats') return

    const surface = getThemeToken(theme, '--bg-surface')
    const muted = getThemeToken(theme, '--text-muted')
    const border = getThemeToken(theme, '--border-subtle')
    const liveColor = getThemeToken(theme, '--accent-emerald')
    const baseColor = getThemeToken(theme, '--accent-blue')

    const chart = createChart(host, {
      layout: { background: { type: ColorType.Solid, color: surface }, textColor: muted },
      grid: { vertLines: { color: border }, horzLines: { color: border } },
      width: host.clientWidth,
      height: 290,
      timeScale: { borderColor: border, timeVisible: true },
      rightPriceScale: { borderColor: border },
    })

    const liveSeries = chart.addSeries(LineSeries, { color: liveColor, lineWidth: 2, title: 'Live' })
    const baseSeries = chart.addSeries(LineSeries, { color: baseColor, lineWidth: 2, title: 'Backtest Baseline' })
    if (vsExpectation && vsExpectation.series.length >= 2) {
      const band2Upper = chart.addSeries(LineSeries, {
        color: getThemeToken(theme, '--text-muted'),
        lineWidth: 1,
        lineStyle: 3,
        title: '+2σ',
      })
      band2Upper.setData(
        vsExpectation.series.map((p) => ({ time: p.timestamp as UTCTimestamp, value: p.upper_2sigma })),
      )
      const band2Lower = chart.addSeries(LineSeries, {
        color: getThemeToken(theme, '--text-muted'),
        lineWidth: 1,
        lineStyle: 3,
        title: '-2σ',
      })
      band2Lower.setData(
        vsExpectation.series.map((p) => ({ time: p.timestamp as UTCTimestamp, value: p.lower_2sigma })),
      )
      const expectedLine = chart.addSeries(LineSeries, {
        color: getThemeToken(theme, '--accent-blue'),
        lineWidth: 2,
        lineStyle: 2,
        title: 'Expected Trajectory',
      })
      expectedLine.setData(
        vsExpectation.series.map((p) => ({ time: p.timestamp as UTCTimestamp, value: p.expected_equity })),
      )
      const actualLine = chart.addSeries(LineSeries, {
        color: getThemeToken(theme, '--accent-emerald'),
        lineWidth: 2,
        title: 'Actual Equity',
      })
      actualLine.setData(
        vsExpectation.series.map((p) => ({ time: p.timestamp as UTCTimestamp, value: p.actual_equity })),
      )
    } else {
      liveSeries.setData(visibleCurve.map((p) => ({ time: p.timestamp as UTCTimestamp, value: p.live_equity })))
      baseSeries.setData(visibleCurve.map((p) => ({ time: p.timestamp as UTCTimestamp, value: p.backtest_baseline })))
    }
    chart.timeScale().fitContent()

    const observer = new ResizeObserver(() => {
      if (host) chart.applyOptions({ width: host.clientWidth })
    })
    observer.observe(host)
    return () => {
      observer.disconnect()
      chart.remove()
    }
  }, [tab, theme, visibleCurve, vsExpectation])

  async function handleStopRun() {
    if (!summary) return
    try {
      try {
        await stopSupervisedDeployment(deploymentId, 'Deployment console stop')
      } catch {
        if (summary.deployment.mode === 'LIVE') await stopLiveStrategyRun(deploymentId)
        else await stopPaperStrategy(deploymentId)
      }
      setFeedback('Deployment stopped cleanly.')
      await loadAll()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Stop failed.')
    }
  }

  async function handleFlatten() {
    try {
      try {
        await liquidateSupervisedDeployment(deploymentId, 'Deployment suite liquidate')
      } catch {
        await flattenAllPositions('Prop-Desk manual flatten all', 'paper')
      }
      setFeedback('Liquidated deployment positions & working orders.')
      await loadAll()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Flatten failed.')
    }
  }

  async function handleKillSwitch() {
    try {
      await triggerRiskKillSwitch({
        reason: `Prop-Desk Emergency Kill Switch (${deploymentId})`,
        flatten_positions: false,
        environment: summary?.deployment.mode === 'LIVE' ? 'live' : 'paper',
      })
      setFeedback('Emergency Kill Switch engaged.')
      await loadAll()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Kill Switch failed.')
    }
  }

  async function handleOrderCancel(order: LiveDeploymentOrderRow) {
    if (summary?.deployment.mode === 'LIVE') {
      setStepUpState({
        action: 'live_order',
        orderId: order.order_id,
        title: `Authorize Live Cancel (${order.symbol})`,
        desc: `Confirm step-up authorization to cancel order ${order.order_id}.`,
      })
      return
    }
    await cancelLiveDeploymentOrder(deploymentId, order.order_id, order.symbol)
    setFeedback(`Cancelled order ${order.order_id}.`)
    await loadAll()
  }

  async function handleBracketSubmit(payload: PaperOrderCreateRequest) {
    await submitPaperOrder(payload)
    setFeedback(`Submitted ${payload.order_type} ${payload.side} order for ${payload.symbol}.`)
    await loadAll()
  }

  const dep = summary?.deployment

  return (
    <div className="grid h-full min-h-0 w-full grid-cols-[minmax(0,1fr)] grid-rows-[48px_minmax(0,1fr)_28px] overflow-hidden bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <TopNav
        activeWorkspaceSection="live"
        environment={dep?.mode === 'LIVE' ? 'live' : 'paper'}
        killSwitchEngaged={riskNews?.guardrails.kill_switch_halted ?? false}
        onKillSwitchToggle={() => void handleKillSwitch()}
      />

      <div className="flex min-h-0 min-w-0 overflow-hidden">
        <WorkspaceLeftRail />
        <main className="min-h-0 min-w-0 flex-1 overflow-y-auto overflow-x-hidden">
          <div className="mx-auto max-w-[1440px] space-y-6 px-6 py-6 lg:px-8 lg:py-8">
        <header className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
          <div>
            <Link
              href="/live"
              className="inline-flex items-center gap-1 text-xs text-[var(--text-muted)] hover:text-[var(--accent-blue)]"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              All Deployments
            </Link>
            <div className="mt-1 flex flex-wrap items-center gap-3">
              <h1 className="text-xl font-bold">
                {dep ? `${dep.symbol} (${dep.timeframe}) • ${dep.mode}` : `Deployment ${deploymentId}`}
              </h1>
              {dep && <RiskLedPill level={dep.risk_level} label={`Risk: ${dep.risk_level.toUpperCase()}`} />}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <button
              type="button"
              onClick={() => setLogsDrawerOpen(true)}
              className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-medium hover:border-[var(--accent-blue)]"
            >
              Logs Drawer
            </button>
            <button
              type="button"
              onClick={() => setBracketOpen(true)}
              className="rounded-md bg-[var(--accent-blue)] px-3 py-1.5 font-semibold text-[var(--text-on-accent)]"
            >
              Bracket Order
            </button>
            <button
              type="button"
              onClick={() => void handleStopRun()}
              className="inline-flex items-center gap-1 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-medium"
            >
              <Square className="h-3 w-3" />
              Stop Run
            </button>
            <button
              type="button"
              onClick={() => void handleFlatten()}
              className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-medium text-[var(--accent-amber)]"
            >
              Flatten All
            </button>
            <button
              type="button"
              onClick={() => void handleKillSwitch()}
              className="inline-flex items-center gap-1 rounded-md bg-[var(--accent-crimson)] px-3 py-1.5 font-semibold text-[var(--text-on-accent)]"
            >
              <AlertOctagon className="h-3.5 w-3.5" />
              Kill Switch
            </button>
          </div>
        </header>

        {(error || feedback) && (
          <div
            className={`rounded-lg border px-4 py-2.5 text-xs ${
              error
                ? 'border-[var(--accent-crimson)] bg-[var(--bg-surface)] text-[var(--accent-crimson)]'
                : 'border-[var(--accent-emerald)] bg-[var(--bg-surface)] text-[var(--accent-emerald)]'
            }`}
          >
            {error || feedback}
          </div>
        )}

        <nav className="flex flex-wrap gap-1.5 border-b border-[var(--border-subtle)] pb-2 text-xs">
          {(
            [
              ['stats', 'Live vs Backtest Expectation'],
              ['orders', `Orders (${orders.length})`],
              ['portfolio', 'Portfolio State'],
              ['risk', 'Risk & News Monitor'],
              ['logs', 'Searchable Live Logs'],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`rounded-md px-3 py-1.5 font-medium transition ${
                tab === id
                  ? 'bg-[var(--accent-blue)] text-[var(--text-on-accent)]'
                  : 'border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-muted)]'
              }`}
            >
              {label}
            </button>
          ))}
        </nav>

        {loading && !summary ? (
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center text-sm text-[var(--text-muted)]">
            Loading live telemetry…
          </div>
        ) : (
          <>
            {tab === 'stats' && summary && (
              <div className="space-y-5">
                <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  {summary.objectives_kpis.map((kpi) => (
                    <KpiSparkCard
                      key={kpi.id}
                      label={kpi.label}
                      value={kpi.value}
                      delta={kpi.delta}
                      points={kpi.points}
                      positive={kpi.positive}
                    />
                  ))}
                </section>

                <div className="grid gap-5 lg:grid-cols-12">
                  <section className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 lg:col-span-8">
                    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="text-sm font-semibold">Live Equity vs Backtest Expectation (±1σ/±2σ Cone)</h2>
                        {vsExpectation && (
                          <span
                            className={`rounded border px-2 py-0.5 font-mono text-[10px] font-semibold ${
                              vsExpectation.status === 'OUTPERFORMING'
                                ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-400'
                                : vsExpectation.status === 'UNDERPERFORMING_DRIFT'
                                  ? 'border-rose-500/40 bg-rose-500/15 text-rose-400'
                                  : 'border-cyan-500/40 bg-cyan-500/15 text-[var(--accent-cyan)]'
                            }`}
                          >
                            {vsExpectation.status} ({vsExpectation.drift_sigma >= 0 ? '+' : ''}
                            {vsExpectation.drift_sigma.toFixed(2)}σ)
                          </span>
                        )}
                      </div>
                      <div className="flex gap-1">
                        {(['1D', '1W', '1M', '3M', 'YTD', '1Y', 'ALL'] as const).map((win) => (
                          <button
                            key={win}
                            type="button"
                            onClick={() => setWindowRange(win)}
                            className={`rounded px-2 py-0.5 font-mono text-[10px] ${
                              windowRange === win
                                ? 'bg-[var(--accent-blue)] text-[var(--text-on-accent)]'
                                : 'bg-[var(--bg-elevated)] text-[var(--text-muted)]'
                            }`}
                          >
                            {win}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div ref={chartHostRef} className="w-full" />
                  </section>

                  <section className="space-y-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 lg:col-span-4">
                    <h2 className="text-sm font-semibold">Account Stack ({summary.account.currency})</h2>
                    <dl className="space-y-2 font-mono text-xs tabular-nums">
                      {[
                        ['Balance', summary.account.balance],
                        ['Equity', summary.account.equity],
                        ['Unrealized PnL', summary.account.unrealized_pnl],
                        ['Realized PnL', summary.account.realized_pnl],
                        ['Margin Used', summary.account.margin_used],
                        ['Margin Available', summary.account.margin_available],
                      ].map(([lbl, val]) => (
                        <div
                          key={String(lbl)}
                          className="flex justify-between rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2"
                        >
                          <dt className="text-[var(--text-muted)]">{lbl}</dt>
                          <dd className="font-semibold">{Number(val).toLocaleString()}</dd>
                        </div>
                      ))}
                    </dl>

                    <div>
                      <p className="mb-2 font-mono text-[10px] uppercase text-[var(--text-muted)]">
                        Profit / Loss Tick Histogram
                      </p>
                      <div className="flex h-20 items-end gap-1.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2">
                        {summary.pnl_distribution.map((bar) => (
                          <div key={bar.bucket} className="flex flex-1 items-end gap-0.5">
                            <span
                              className="flex-1 rounded-t bg-[var(--accent-emerald)]"
                              style={{ height: `${Math.min(100, Math.max(8, bar.profit / 2))}%` }}
                            />
                            <span
                              className="flex-1 rounded-t bg-[var(--accent-crimson)]"
                              style={{ height: `${Math.min(100, Math.max(8, bar.loss / 2))}%` }}
                            />
                          </div>
                        ))}
                      </div>
                    </div>
                  </section>
                </div>
              </div>
            )}

            {tab === 'orders' && (
              <section className="overflow-x-auto rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
                <table className="w-full min-w-[780px] border-collapse text-left font-mono text-xs tabular-nums">
                  <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] text-[10px] uppercase text-[var(--text-muted)]">
                    <tr>
                      <th className="px-3 py-2.5">Client Order ID</th>
                      <th className="px-3 py-2.5">Symbol</th>
                      <th className="px-3 py-2.5">Side / Type</th>
                      <th className="px-3 py-2.5 text-right">Qty / Filled</th>
                      <th className="px-3 py-2.5 text-right">Fill Price</th>
                      <th className="px-3 py-2.5 text-right">Slippage</th>
                      <th className="px-3 py-2.5">Status</th>
                      <th className="px-3 py-2.5 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {orders.length === 0 ? (
                      <tr>
                        <td colSpan={8} className="px-4 py-8 text-center text-[var(--text-muted)]">
                          No orders recorded for this deployment yet.
                        </td>
                      </tr>
                    ) : (
                      orders.map((ord) => (
                        <tr key={ord.order_id} className="hover:bg-[var(--bg-elevated)]">
                          <td className="px-3 py-2">{ord.client_order_id}</td>
                          <td className="px-3 py-2 font-semibold">{ord.symbol}</td>
                          <td className="px-3 py-2">
                            <span
                              className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                                ord.side === 'BUY'
                                  ? 'bg-[color-mix(in_srgb,var(--accent-emerald)_15%,transparent)] text-[var(--accent-emerald)]'
                                  : 'bg-[color-mix(in_srgb,var(--accent-crimson)_15%,transparent)] text-[var(--accent-crimson)]'
                              }`}
                            >
                              {ord.side}
                            </span>{' '}
                            {ord.order_type}
                          </td>
                          <td className="px-3 py-2 text-right">
                            {ord.qty} / {ord.filled_qty}
                          </td>
                          <td className="px-3 py-2 text-right">
                            {ord.fill_price !== null && ord.fill_price !== undefined
                              ? ord.fill_price.toFixed(2)
                              : '—'}
                          </td>
                          <td className="px-3 py-2 text-right">{ord.slippage_bps} bps</td>
                          <td className="px-3 py-2">{ord.status}</td>
                          <td className="px-3 py-2 text-right">
                            <button
                              type="button"
                              onClick={() => void handleOrderCancel(ord)}
                              className="rounded border border-[var(--border-subtle)] px-2 py-0.5 text-[10px] text-[var(--accent-crimson)]"
                            >
                              Cancel
                            </button>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </section>
            )}

            {tab === 'portfolio' && portfolio && (
              <div className="space-y-4">
                <section className="grid gap-3 sm:grid-cols-4 font-mono tabular-nums">
                  {[
                    ['Cash', `${portfolio.currency} ${portfolio.cash.toLocaleString()}`],
                    ['Equity', `${portfolio.currency} ${portfolio.equity.toLocaleString()}`],
                    ['Unrealized PnL', `${portfolio.unrealized_pnl.toFixed(2)}`],
                    ['Margin Utilization', `${portfolio.margin_utilization_pct.toFixed(2)}%`],
                  ].map(([label, val]) => (
                    <div
                      key={String(label)}
                      className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4"
                    >
                      <p className="text-[10px] uppercase text-[var(--text-muted)]">{label}</p>
                      <p className="mt-1 text-lg font-bold">{val}</p>
                    </div>
                  ))}
                </section>
                <section className="overflow-x-auto rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
                  <table className="w-full border-collapse text-left font-mono text-xs tabular-nums">
                    <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] text-[10px] uppercase text-[var(--text-muted)]">
                      <tr>
                        <th className="px-3 py-2.5">Symbol</th>
                        <th className="px-3 py-2.5">Side</th>
                        <th className="px-3 py-2.5 text-right">Qty</th>
                        <th className="px-3 py-2.5 text-right">Avg Entry</th>
                        <th className="px-3 py-2.5 text-right">Mark Price</th>
                        <th className="px-3 py-2.5 text-right">Unrealized PnL</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border-subtle)]">
                      {portfolio.holdings.length === 0 ? (
                        <tr>
                          <td colSpan={6} className="px-4 py-8 text-center text-[var(--text-muted)]">
                            Flat book — no open positions currently held.
                          </td>
                        </tr>
                      ) : (
                        portfolio.holdings.map((h) => (
                          <tr key={h.symbol}>
                            <td className="px-3 py-2 font-semibold">{h.symbol}</td>
                            <td className="px-3 py-2">{h.side}</td>
                            <td className="px-3 py-2 text-right">{h.qty}</td>
                            <td className="px-3 py-2 text-right">{h.avg_entry_price.toFixed(2)}</td>
                            <td className="px-3 py-2 text-right">{h.mark_price.toFixed(2)}</td>
                            <td className="px-3 py-2 text-right">{h.unrealized_pnl.toFixed(2)}</td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </section>
              </div>
            )}

            {tab === 'risk' && riskNews && (
              <div className="grid gap-5 lg:grid-cols-12">
                <section className="space-y-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 lg:col-span-6">
                  <h2 className="flex items-center gap-2 text-sm font-semibold">
                    <ShieldAlert className="h-4 w-4 text-[var(--accent-blue)]" />
                    SEBI 2026 &amp; Binance Risk Guardrails
                  </h2>
                  <dl className="grid grid-cols-2 gap-2.5 font-mono text-xs tabular-nums">
                    {[
                      ['Daily Loss %', `${riskNews.guardrails.daily_loss_pct}% / ${riskNews.guardrails.daily_loss_limit_pct}%`],
                      ['Notional Cap', `${riskNews.guardrails.notional_used_pct}% / ${riskNews.guardrails.max_order_notional_pct}%`],
                      ['Order Rate', `${riskNews.guardrails.orders_per_sec} / ${riskNews.guardrails.ops_limit} ops/s`],
                      ['Reconciler', riskNews.guardrails.reconciler_state],
                      ['Kotak Session', riskNews.guardrails.kotak_session_state],
                      ['Kotak Algo ID', riskNews.guardrails.kotak_algo_id],
                      ['Static IPv4', riskNews.guardrails.kotak_static_ip || 'Unverified'],
                      ['Binance WS v3', riskNews.guardrails.binance_ws_connected ? 'Connected' : 'Standby'],
                    ].map(([lbl, val]) => (
                      <div
                        key={String(lbl)}
                        className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5"
                      >
                        <dt className="text-[10px] text-[var(--text-muted)]">{lbl}</dt>
                        <dd className="mt-0.5 font-semibold">{val}</dd>
                      </div>
                    ))}
                  </dl>
                </section>

                <section className="space-y-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 lg:col-span-6">
                  <h2 className="text-sm font-semibold">Live Symbol &amp; Market News Monitor</h2>
                  <div className="space-y-2.5">
                    {riskNews.news.map((item) => (
                      <div
                        key={item.id}
                        className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2 font-mono text-[10px]">
                          <span className="text-[var(--accent-blue)]">{item.source}</span>
                          <span
                            className={`rounded px-1.5 py-0.5 font-semibold ${
                              item.severity === 'HIGH'
                                ? 'bg-[color-mix(in_srgb,var(--accent-crimson)_15%,transparent)] text-[var(--accent-crimson)]'
                                : 'bg-[color-mix(in_srgb,var(--accent-emerald)_15%,transparent)] text-[var(--accent-emerald)]'
                            }`}
                          >
                            {item.severity}
                          </span>
                        </div>
                        <p className="mt-1 font-medium text-[var(--text-primary)]">{item.headline}</p>
                      </div>
                    ))}
                  </div>
                </section>
              </div>
            )}

            {tab === 'logs' && (
              <section className="space-y-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                    Searchable Live Logs (/ws/logs/{deploymentId})
                  </h2>
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <label className="relative">
                      <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-[var(--text-muted)]" />
                      <input
                        value={logQuery}
                        onChange={(e) => setLogQuery(e.target.value)}
                        placeholder="Filter keyword..."
                        className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] py-1 pl-8 pr-2.5 font-mono text-xs"
                      />
                    </label>
                    <select
                      value={logLevel}
                      onChange={(e) => setLogLevel(e.target.value)}
                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 font-mono text-xs"
                    >
                      <option value="">All Levels</option>
                      <option value="INFO">INFO</option>
                      <option value="WARN">WARN</option>
                      <option value="ERROR">ERROR</option>
                      <option value="CRITICAL">CRITICAL</option>
                    </select>
                    <button
                      type="button"
                      onClick={async () => {
                        const fresh = await fetchDeploymentLogs(deploymentId, {
                          q: logQuery,
                          level: logLevel,
                          limit: 500,
                        })
                        setLogItems(fresh)
                      }}
                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 font-mono text-xs hover:border-[var(--accent-cyan)]"
                    >
                      Search Server
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        const lines = [
                          ...logItems.map((i) => `${i.created_at} [${i.level}] ${i.message}`),
                          ...logs,
                        ].join('\n')
                        const url = URL.createObjectURL(new Blob([lines], { type: 'text/plain' }))
                        const a = document.createElement('a')
                        a.href = url
                        a.download = `quantloom-deployment-${deploymentId.slice(0, 8)}.log`
                        a.click()
                        URL.revokeObjectURL(url)
                      }}
                      className="inline-flex items-center gap-1 rounded bg-[var(--accent-blue)] px-2.5 py-1 font-mono text-xs font-semibold text-[var(--text-on-accent)]"
                    >
                      <Download className="h-3 w-3" /> Download .log
                    </button>
                  </div>
                </div>
                <div className="max-h-80 space-y-1 overflow-y-auto rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono text-xs">
                  {logItems.length === 0 && logs.length === 0 ? (
                    <p className="text-[var(--text-muted)]">
                      Listening for live strategy logs on WebSocket channel…
                    </p>
                  ) : (
                    <>
                      {logItems
                        .filter((item) => {
                          if (logLevel && item.level !== logLevel) return false
                          if (logQuery.trim() && !item.message.toLowerCase().includes(logQuery.trim().toLowerCase())) {
                            return false
                          }
                          return true
                        })
                        .map((item) => (
                          <div key={item.id} className="flex gap-2">
                            <span className="shrink-0 tabular-nums text-[var(--text-muted)]">
                              {item.created_at.slice(11, 19)}
                            </span>
                            <span
                              className={
                                item.level === 'CRITICAL' || item.level === 'ERROR'
                                  ? 'font-semibold text-rose-400'
                                  : item.level === 'WARN'
                                    ? 'font-semibold text-[var(--accent-amber)]'
                                    : 'text-[var(--accent-cyan)]'
                              }
                            >
                              [{item.level}]
                            </span>
                            <span className="whitespace-pre-wrap text-[var(--text-primary)]">
                              {item.message}
                            </span>
                          </div>
                        ))}
                      {logs
                        .filter(
                          (ln) =>
                            !logQuery.trim() || ln.toLowerCase().includes(logQuery.trim().toLowerCase()),
                        )
                        .map((ln, idx) => (
                          <div key={`ws-${idx}`} className="text-[var(--text-primary)]">
                            {ln}
                          </div>
                        ))}
                    </>
                  )}
                </div>
              </section>
            )}
          </>
        )}
          </div>
      </main>
      </div>

      <TelemetryStatusBar
        indexTicks={[]}
        wsStatus="connected"
        wsLatencyMs={null}
        providerStatus={null}
        telemetry={null}
        refreshingIp={false}
        onRefreshIp={() => {}}
      />

      <BracketOrderModal
        open={bracketOpen}
        symbol={dep?.symbol || 'BTCUSDT'}
        lastPrice={paperAcct?.positions[0]?.mark_price ?? null}
        account={paperAcct}
        onClose={() => setBracketOpen(false)}
        onSubmit={handleBracketSubmit}
      />

      <SlideOverDrawer
        open={logsDrawerOpen}
        title={`Per-Run Logs & Risk Telemetry — ${dep?.symbol || deploymentId.slice(0, 8)}`}
        subtitle={`Mode: ${dep?.mode || 'PAPER'} · Broker: ${dep?.broker_id || 'quantloom_local'}`}
        onClose={() => setLogsDrawerOpen(false)}
        width="lg"
      >
        <div className="space-y-4">
          {riskNews && (
            <div className="grid grid-cols-2 gap-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono text-xs">
              <div>
                <p className="text-[10px] uppercase text-[var(--text-muted)]">Reconciler</p>
                <p className="mt-0.5 font-semibold tabular-nums">{riskNews.guardrails.reconciler_state}</p>
              </div>
              <div>
                <p className="text-[10px] uppercase text-[var(--text-muted)]">Daily Loss Used</p>
                <p className="mt-0.5 font-semibold tabular-nums">
                  {riskNews.guardrails.daily_loss_pct.toFixed(2)}% / {riskNews.guardrails.daily_loss_limit_pct.toFixed(2)}%
                </p>
              </div>
              <div>
                <p className="text-[10px] uppercase text-[var(--text-muted)]">Orders / Sec Cap</p>
                <p className="mt-0.5 font-semibold tabular-nums">
                  {riskNews.guardrails.orders_per_sec} / {riskNews.guardrails.ops_limit}
                </p>
              </div>
              <div>
                <p className="text-[10px] uppercase text-[var(--text-muted)]">Kotak Session</p>
                <p className="mt-0.5 font-semibold tabular-nums">{riskNews.guardrails.kotak_session_state}</p>
              </div>
            </div>
          )}

          <div className="space-y-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono text-[11px]">
            {logItems.length === 0 && logs.length === 0 ? (
              <p className="text-[var(--text-muted)]">No execution log entries recorded yet.</p>
            ) : (
              <>
                {logItems.slice(0, 100).map((item) => (
                  <div key={`drawer-${item.id}`} className="flex gap-2 border-b border-[var(--border-subtle)]/50 pb-1">
                    <span className="shrink-0 text-[var(--text-muted)] tabular-nums">
                      {item.created_at.slice(11, 19)}
                    </span>
                    <span className="shrink-0 font-semibold text-[var(--accent-cyan)]">
                      [{item.level}]
                    </span>
                    <span className="whitespace-pre-wrap break-words text-[var(--text-primary)]">
                      {item.message}
                    </span>
                  </div>
                ))}
                {logs.slice(0, 50).map((ln, idx) => (
                  <div key={`drawer-ws-${idx}`} className="text-[var(--text-primary)]">
                    {ln}
                  </div>
                ))}
              </>
            )}
          </div>
        </div>
      </SlideOverDrawer>

      <StepUpConfirmModal
        open={Boolean(stepUpState)}
        action={stepUpState?.action ?? null}
        title={stepUpState?.title ?? ''}
        description={stepUpState?.desc ?? ''}
        onClose={() => setStepUpState(null)}
        onAuthorized={async (token) => {
          if (stepUpState?.orderId) {
            await cancelLiveDeploymentOrder(deploymentId, stepUpState.orderId, dep?.symbol, token)
            setFeedback(`Step-up authorized cancel of ${stepUpState.orderId}.`)
            await loadAll()
          }
          setStepUpState(null)
        }}
      />
    </div>
  )
}
