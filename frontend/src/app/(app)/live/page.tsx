'use client'

import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import { Activity, ArrowRight, Flame, Play, Plus, Square, X } from 'lucide-react'
import { StepUpConfirmModal } from '@/components/StepUpConfirmModal'
import { TelemetryStatusBar } from '@/components/TelemetryStatusBar'
import { TopNav } from '@/components/TopNav'
import { WorkspaceLeftRail } from '@/components/WorkspaceLeftRail'
import { RiskLedPill } from '@/components/ui/RiskLedPill'
import {
  createSupervisedDeployment,
  fetchLiveDeployments,
  liquidateSupervisedDeployment,
  stopSupervisedDeployment,
} from '@/lib/api'
import type { LiveDeploymentSummary, MarketTimeframe } from '@/lib/types'

function formatUptime(sec: number): string {
  const s = Math.max(0, Math.floor(sec))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const rem = s % 60
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(rem).padStart(2, '0')}`
}

export default function LiveDeploymentsIndexPage() {
  const [items, setItems] = useState<LiveDeploymentSummary[]>([])
  const [tickSec, setTickSec] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const [launchOpen, setLaunchOpen] = useState(false)
  const [launchSymbol, setLaunchSymbol] = useState('BTCUSDT')
  const [launchMode, setLaunchMode] = useState<'PAPER' | 'LIVE'>('PAPER')
  const [launchBroker, setLaunchBroker] = useState('quantloom_local')
  const [launchTimeframe, setLaunchTimeframe] = useState<MarketTimeframe>('1h')
  const [busyId, setBusyId] = useState<string | null>(null)

  const [stepUpPending, setStepUpPending] = useState<{
    action: 'live_strategy_start' | 'live_order' | 'flatten_all'
    title: string
    desc: string
    runFn: (token: string) => Promise<void>
  } | null>(null)

  const loadFleet = useCallback(async () => {
    try {
      const list = await fetchLiveDeployments()
      setItems(list)
      setTickSec(0)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load deployments.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadFleet()
    const timer = window.setInterval(() => setTickSec((t) => t + 1), 1000)
    return () => window.clearInterval(timer)
  }, [loadFleet])

  async function executeStop(dep: LiveDeploymentSummary, token?: string) {
    if (dep.mode === 'LIVE' && !token) {
      setStepUpPending({
        action: 'live_order',
        title: `Authorize Stop (${dep.symbol})`,
        desc: `Confirm step-up verification to stop LIVE deployment ${dep.deployment_id.slice(0, 8)} and cancel open orders.`,
        runFn: async (t) => executeStop(dep, t),
      })
      return
    }
    setBusyId(dep.deployment_id)
    setError(null)
    try {
      await stopSupervisedDeployment(dep.deployment_id, 'Fleet console stop', token)
      setNotice(`Stopped ${dep.symbol} (${dep.deployment_id.slice(0, 8)}).`)
      await loadFleet()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Stop failed.')
    } finally {
      setBusyId(null)
    }
  }

  async function executeLiquidate(dep: LiveDeploymentSummary, token?: string) {
    if (dep.mode === 'LIVE' && !token) {
      setStepUpPending({
        action: 'flatten_all',
        title: `Authorize Liquidate (${dep.symbol})`,
        desc: `Confirm step-up verification to cancel orders and flatten positions strictly for LIVE deployment ${dep.deployment_id.slice(0, 8)}.`,
        runFn: async (t) => executeLiquidate(dep, t),
      })
      return
    }
    if (!window.confirm(`Cancel working orders & flatten open positions for ${dep.symbol}?`)) return
    setBusyId(dep.deployment_id)
    setError(null)
    try {
      await liquidateSupervisedDeployment(dep.deployment_id, 'Fleet per-deployment liquidate', token)
      setNotice(`Liquidated ${dep.symbol} (${dep.deployment_id.slice(0, 8)}).`)
      await loadFleet()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Liquidation failed.')
    } finally {
      setBusyId(null)
    }
  }

  async function handleLaunchSubmit(e: React.FormEvent, stepUpToken?: string) {
    e.preventDefault()
    if (launchMode === 'LIVE' && !stepUpToken) {
      setStepUpPending({
        action: 'live_strategy_start',
        title: `Launch LIVE Deployment (${launchSymbol})`,
        desc: `Authorize launching supervised LIVE deployment on ${launchBroker} for ${launchSymbol}.`,
        runFn: async (t) => {
          await createSupervisedDeployment(
            {
              broker: launchBroker,
              mode: launchMode,
              symbol: launchSymbol,
              timeframe: launchTimeframe,
            },
            t,
          )
          setLaunchOpen(false)
          setNotice(`Launched supervised LIVE deployment on ${launchSymbol}.`)
          await loadFleet()
        },
      })
      return
    }
    setError(null)
    try {
      await createSupervisedDeployment(
        {
          broker: launchBroker,
          mode: launchMode,
          symbol: launchSymbol,
          timeframe: launchTimeframe,
        },
        stepUpToken,
      )
      setLaunchOpen(false)
      setNotice(`Launched supervised ${launchMode} deployment on ${launchSymbol}.`)
      await loadFleet()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to launch deployment.')
    }
  }

  return (
    <div className="grid h-full min-h-0 w-full grid-cols-[minmax(0,1fr)] grid-rows-[48px_minmax(0,1fr)_28px] overflow-hidden bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <TopNav activeWorkspaceSection="live" environment="live" />

      <div className="flex min-h-0 min-w-0 overflow-hidden">
        <WorkspaceLeftRail />
        <main className="min-h-0 min-w-0 flex-1 overflow-y-auto overflow-x-hidden">
          <div className="mx-auto max-w-[1440px] space-y-6 px-6 py-6 lg:px-8 lg:py-8">
        <header className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-emerald)]">
              Multi-Deployment Prop-Desk Supervisor
            </p>
            <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold">
              <Activity className="h-6 w-6 text-[var(--accent-blue)]" />
              Live &amp; Paper Execution Fleet
            </h1>
            <p className="mt-1 text-sm text-[var(--text-muted)]">
              Monitor concurrent supervised deployments, crash-loop restarts, live drift vs expectation, and per-deployment Stop &amp; Liquidate controls.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setLaunchOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-[var(--text-on-accent)]"
            >
              <Plus className="h-3.5 w-3.5" />
              Launch Deployment
            </button>
            <Link
              href="/lab"
              className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 py-2 text-xs font-medium"
            >
              Open Lab
            </Link>
          </div>
        </header>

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

        {loading ? (
          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center text-sm text-[var(--text-muted)]">
            Loading live &amp; paper fleet…
          </div>
        ) : items.length === 0 ? (
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center">
            <p className="text-sm text-[var(--text-muted)]">
              No active LIVE or PAPER deployments yet. Launch a supervised deployment or deploy from Strategy Lab.
            </p>
            <button
              type="button"
              onClick={() => setLaunchOpen(true)}
              className="mt-4 inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-[var(--text-on-accent)]"
            >
              <Play className="h-3.5 w-3.5" /> Launch Supervised Run
            </button>
          </div>
        ) : (
          <section className="overflow-x-auto rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
            <table className="ql-table-standard w-full border-collapse text-left text-xs">
              <thead className="sticky top-0 z-10 border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                <tr>
                  <th className="px-3 py-2.5">Deployment / Symbol</th>
                  <th className="px-2.5 py-2.5">Mode</th>
                  <th className="px-2.5 py-2.5">Broker</th>
                  <th className="px-2.5 py-2.5">Status</th>
                  <th className="hidden px-2.5 py-2.5 text-right xl:table-cell">Uptime</th>
                  <th className="hidden px-2.5 py-2.5 text-right xl:table-cell">Restarts</th>
                  <th className="px-2.5 py-2.5 text-right">Unrealized P&amp;L</th>
                  <th className="px-2.5 py-2.5 text-right">Realized P&amp;L</th>
                  <th className="px-3 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {items.map((dep) => {
                  const running = dep.status === 'RUNNING' || dep.status === 'RESTARTING'
                  const uptime = (dep.uptime_seconds ?? 0) + (running ? tickSec : 0)
                  const uPnl = Number(dep.unrealized_pnl ?? 0)
                  const rPnl = Number(dep.realized_pnl ?? 0)
                  const brokerHealthy = dep.status !== 'CRASH_LOOP_HALTED'
                  return (
                    <tr key={dep.deployment_id} className="hover:bg-[var(--bg-elevated)]">
                      <td className="px-3 py-2">
                        <div className="font-semibold text-[var(--text-primary)]">
                          {dep.symbol} · {dep.timeframe}
                        </div>
                        <div className="font-mono text-[10px] text-[var(--text-muted)]">
                          {dep.deployment_id.slice(0, 8)}
                        </div>
                      </td>
                      <td className="px-2.5 py-2">
                        <span
                          className={`rounded px-2 py-0.5 font-mono text-[10px] font-semibold ${
                            dep.mode === 'LIVE'
                              ? 'bg-amber-500/15 text-[var(--accent-amber)]'
                              : 'bg-cyan-500/15 text-[var(--accent-cyan)]'
                          }`}
                        >
                          {dep.mode}
                        </span>
                      </td>
                      <td className="px-2.5 py-2 font-mono text-[11px]">
                        <span className="inline-flex items-center gap-1.5">
                          <span
                            className={`h-2 w-2 rounded-full ${
                              brokerHealthy ? 'bg-emerald-400' : 'bg-rose-500'
                            }`}
                          />
                          {dep.broker_id}
                        </span>
                      </td>
                      <td className="px-2.5 py-2">
                        <RiskLedPill
                          level={
                            dep.status === 'CRASH_LOOP_HALTED'
                              ? 'high'
                              : dep.status === 'RESTARTING'
                                ? 'medium'
                                : dep.risk_level
                          }
                          label={dep.status}
                        />
                      </td>
                      <td className="hidden px-2.5 py-2 text-right font-mono tabular-nums text-[var(--text-muted)] xl:table-cell">
                        {formatUptime(uptime)}
                      </td>
                      <td className="hidden px-2.5 py-2 text-right font-mono tabular-nums xl:table-cell">
                        {dep.restart_count ?? 0}/3
                      </td>
                      <td
                        className={`px-2.5 py-2 text-right font-mono font-semibold tabular-nums ${
                          uPnl >= 0 ? 'text-[var(--accent-emerald)]' : 'text-[var(--accent-crimson)]'
                        }`}
                      >
                        {uPnl >= 0 ? '+' : ''}
                        {uPnl.toFixed(2)}
                      </td>
                      <td
                        className={`px-2.5 py-2 text-right font-mono font-semibold tabular-nums ${
                          rPnl >= 0 ? 'text-[var(--accent-emerald)]' : 'text-[var(--accent-crimson)]'
                        }`}
                      >
                        {rPnl >= 0 ? '+' : ''}
                        {rPnl.toFixed(2)}
                      </td>
                      <td className="px-3 py-2 text-right">
                        <div className="inline-flex items-center gap-1 whitespace-nowrap">
                          <Link
                            href={`/live/${dep.deployment_id}`}
                            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-[11px] font-medium hover:border-[var(--accent-cyan)]"
                          >
                            Suite <ArrowRight className="h-3 w-3" />
                          </Link>
                          <button
                            type="button"
                            disabled={busyId === dep.deployment_id || !running}
                            onClick={() => void executeStop(dep)}
                            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-[11px] disabled:opacity-45"
                          >
                            <Square className="h-3 w-3" /> Stop
                          </button>
                          <button
                            type="button"
                            disabled={busyId === dep.deployment_id || dep.status === 'LIQUIDATED'}
                            onClick={() => void executeLiquidate(dep)}
                            className="inline-flex items-center gap-1 rounded border border-rose-500/40 px-2 py-1 text-[11px] font-semibold text-rose-400 hover:bg-rose-500/10 disabled:opacity-45"
                          >
                            <Flame className="h-3 w-3" /> Liquidate
                          </button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </section>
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

      {launchOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--bg-overlay)] p-4 backdrop-blur-xs">
          <form
            onSubmit={(e) => void handleLaunchSubmit(e)}
            className="w-full max-w-md space-y-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-6 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h2 className="font-heading text-base font-semibold">Launch Supervised Deployment</h2>
              <button type="button" onClick={() => setLaunchOpen(false)}>
                <X className="h-4 w-4 text-[var(--text-muted)]" />
              </button>
            </div>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <label className="grid gap-1">
                <span>Symbol</span>
                <input
                  value={launchSymbol}
                  onChange={(e) => setLaunchSymbol(e.target.value.toUpperCase())}
                  required
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono"
                />
              </label>
              <label className="grid gap-1">
                <span>Timeframe</span>
                <select
                  value={launchTimeframe}
                  onChange={(e) => setLaunchTimeframe(e.target.value as MarketTimeframe)}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono"
                >
                  {(['1m', '5m', '15m', '1h', '1d'] as const).map((tf) => (
                    <option key={tf} value={tf}>
                      {tf}
                    </option>
                  ))}
                </select>
              </label>
              <label className="grid gap-1">
                <span>Execution Mode</span>
                <select
                  value={launchMode}
                  onChange={(e) => setLaunchMode(e.target.value as 'PAPER' | 'LIVE')}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
                >
                  <option value="PAPER">PAPER (Supervised)</option>
                  <option value="LIVE">LIVE (Step-Up Protected)</option>
                </select>
              </label>
              <label className="grid gap-1">
                <span>Broker</span>
                <select
                  value={launchBroker}
                  onChange={(e) => setLaunchBroker(e.target.value)}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
                >
                  <option value="quantloom_local">QuantLoom Local Paper</option>
                  <option value="binance">Binance Testnet/Spot</option>
                  <option value="kotak_neo">Kotak Neo NFO/Cash</option>
                  <option value="alpaca">Alpaca Paper/Live</option>
                </select>
              </label>
            </div>
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-[11px] text-[var(--text-muted)]">
              Live &amp; paper execution carries market risk. Review the{' '}
              <Link href="/legal/disclaimer" className="text-[var(--accent-blue)] underline">
                Algorithmic Trading Risk Disclaimer
              </Link>{' '}
              before enabling live capital.
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setLaunchOpen(false)}
                className="rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded bg-[var(--accent-blue)] px-4 py-1.5 text-xs font-semibold text-[var(--text-on-accent)]"
              >
                Start Deployment
              </button>
            </div>
          </form>
        </div>
      )}

      <StepUpConfirmModal
        open={Boolean(stepUpPending)}
        action={stepUpPending?.action ?? null}
        title={stepUpPending?.title ?? ''}
        description={stepUpPending?.desc ?? ''}
        onClose={() => setStepUpPending(null)}
        onAuthorized={async (token) => {
          const fn = stepUpPending?.runFn
          setStepUpPending(null)
          if (fn) await fn(token)
        }}
      />
    </div>
  )
}
