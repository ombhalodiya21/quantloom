'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { ArrowLeft, Award, CheckCircle2, Layers, Play, Plus, ShieldCheck, Sliders, Square, Terminal, Trash2 } from 'lucide-react'
import { TopNav } from '@/components/TopNav'
import { SlideOverDrawer } from '@/components/ui/SlideOverDrawer'
import { STRATEGY_TEMPLATES } from '@/components/ide/templates'
import {
  cancelOptimizationJob,
  createOptimizationJob,
  fetchOptimizationJob,
  fetchOptimizationJobs,
  fetchProjectFiles,
  getOptimizationWebSocketUrl,
  saveProjectFile,
} from '@/lib/api'
import type {
  CommissionModel,
  MarketTimeframe,
  OptimizationJobDetail,
  OptimizationJobSummary,
  OptimizationMode,
  OptimizationObjective,
  OptimizationTrial,
  ParamRangeSpec,
  ProjectFileRecord,
  WalkForwardCell,
} from '@/lib/types'

function countAxisPoints(spec: ParamRangeSpec): number {
  const minV = Number(spec.min_val)
  const maxV = Number(spec.max_val)
  const stepV = Number(spec.step)
  if (!Number.isFinite(minV) || !Number.isFinite(maxV) || !Number.isFinite(stepV) || stepV <= 0 || maxV < minV) {
    return 0
  }
  return Math.min(200, Math.floor((maxV - minV + 1e-9) / stepV) + 1)
}

function applyBestParamsToSource(source: string, params: Record<string, number>): string {
  const lines = source.split(/\r?\n/)
  const updatedLines = lines.map((line) => {
    for (const [key, val] of Object.entries(params)) {
      const selfPattern = new RegExp(`^(\\s*self\\.${key}\\s*=\\s*)([^#\\r\\n]+)(.*)$`)
      const topPattern = new RegExp(`^(${key}\\s*=\\s*)([^#\\r\\n]+)(.*)$`)
      if (selfPattern.test(line)) {
        return line.replace(selfPattern, `$1${val}$3`)
      }
      if (topPattern.test(line)) {
        return line.replace(topPattern, `$1${val}$3`)
      }
    }
    return line
  })

  const joined = updatedLines.join('\n')
  const paramsHeader = `PARAMS = ${JSON.stringify(params)}`
  if (/^PARAMS\s*=.*$/m.test(joined)) {
    return joined.replace(/^PARAMS\s*=.*$/m, paramsHeader)
  }
  return `${paramsHeader}\n${joined}`
}

export default function ProjectOptimizePage() {
  const params = useParams<{ id: string }>()
  const projectId = String(params?.id || '')

  const [strategyFile, setStrategyFile] = useState<ProjectFileRecord | null>(null)
  const [strategyCode, setStrategyCode] = useState(STRATEGY_TEMPLATES[0].code)
  const [symbol, setSymbol] = useState('BTCUSDT')
  const [timeframe, setTimeframe] = useState<MarketTimeframe>('1h')
  const [mode, setMode] = useState<OptimizationMode>('GRID')
  const [objective, setObjective] = useState<OptimizationObjective>('sharpe')
  const [maxTrials, setMaxTrials] = useState(25)
  const [populationSize, setPopulationSize] = useState(8)
  const [generations, setGenerations] = useState(3)
  const [crossoverRate, setCrossoverRate] = useState(0.7)
  const [mutationRate, setMutationRate] = useState(0.25)
  const [elitism, setElitism] = useState(1)
  const [initialCapital, setInitialCapital] = useState(100000)
  const [slippageBps, setSlippageBps] = useState(5)
  const [commissionModel, setCommissionModel] = useState<CommissionModel>('binance_spot')
  const [commissionPct, setCommissionPct] = useState(0.1)
  const [paramSpecs, setParamSpecs] = useState<ParamRangeSpec[]>([
    { name: 'fast_period', min_val: 5, max_val: 15, step: 5, param_type: 'int' },
    { name: 'slow_period', min_val: 20, max_val: 40, step: 10, param_type: 'int' },
  ])

  const [jobs, setJobs] = useState<OptimizationJobSummary[]>([])
  const [activeJob, setActiveJob] = useState<OptimizationJobDetail | null>(null)
  const [selectedTrial, setSelectedTrial] = useState<OptimizationTrial | null>(null)
  const [selectedWfmCell, setSelectedWfmCell] = useState<WalkForwardCell | null>(null)
  const [sppDrawerOpen, setSppDrawerOpen] = useState(false)
  const [sortCol, setSortCol] = useState<'objective' | 'return' | 'sharpe' | 'drawdown'>('objective')
  const [submitting, setSubmitting] = useState(false)
  const [applyFeedback, setApplyFeedback] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const estimatedGridCount = useMemo(() => {
    if (paramSpecs.length === 0) return 0
    return paramSpecs.reduce((acc, spec) => acc * countAxisPoints(spec), 1)
  }, [paramSpecs])

  const loadJobDetail = useCallback(async (jobId: string, resetDrawer = false) => {
    try {
      const detail = await fetchOptimizationJob(jobId)
      setActiveJob(detail)
      if (resetDrawer) {
        setSelectedWfmCell(null)
        setSelectedTrial(null)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load optimization job.')
    }
  }, [])

  useEffect(() => {
    if (!projectId) return
    void fetchProjectFiles(projectId)
      .then((files) => {
        const picked =
          files.find((f) => f.path.endsWith('strategy.py')) ||
          files.find((f) => f.path.endsWith('.py')) ||
          files[0]
        if (picked) {
          setStrategyFile(picked)
          setStrategyCode(picked.content)
        }
      })
      .catch(() => undefined)

    void fetchOptimizationJobs(projectId)
      .then((list) => {
        setJobs(list)
        if (list.length > 0) {
          void loadJobDetail(list[0].id)
        }
      })
      .catch(() => undefined)
  }, [loadJobDetail, projectId])

  useEffect(() => {
    if (!activeJob) return
    if (activeJob.status !== 'PENDING' && activeJob.status !== 'RUNNING') return

    let ws: WebSocket | null = null
    try {
      ws = new WebSocket(getOptimizationWebSocketUrl(activeJob.id))
      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(String(evt.data)) as { type?: string }
          if (msg.type === 'progress' || msg.type === 'done' || msg.type === 'wfm_done' || msg.type === 'snapshot') {
            void loadJobDetail(activeJob.id)
          }
        } catch {
          // Ignore malformed WS message
        }
      }
    } catch {
      // Fallback to interval polling
    }

    const timer = window.setInterval(() => {
      void loadJobDetail(activeJob.id)
    }, 1200)

    return () => {
      window.clearInterval(timer)
      ws?.close()
    }
  }, [activeJob, loadJobDetail])

  function updateSpec(idx: number, patch: Partial<ParamRangeSpec>) {
    setParamSpecs((prev) => prev.map((row, i) => (i === idx ? { ...row, ...patch } : row)))
  }

  async function handleStartOptimization() {
    setError(null)
    setApplyFeedback(null)
    if (mode === 'GRID' && estimatedGridCount > 200) {
      setError('Grid space exceeds the 200-trial limit. Increase step size or switch to RANDOM mode.')
      return
    }
    if (estimatedGridCount <= 0) {
      setError('Define valid min, max, and positive step ranges before running.')
      return
    }
    setSubmitting(true)
    try {
      const created = await createOptimizationJob({
        project_id: projectId,
        symbol,
        timeframe,
        mode,
        objective,
        param_space: paramSpecs,
        max_trials: maxTrials,
        population_size: populationSize,
        generations,
        crossover_rate: crossoverRate,
        mutation_rate: mutationRate,
        elitism,
        initial_capital: initialCapital,
        slippage_bps: slippageBps,
        commission_model: commissionModel,
        commission_pct: commissionPct,
        code: strategyCode,
      })
      setJobs((prev) => [created, ...prev])
      await loadJobDetail(created.id)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start optimization.')
    } finally {
      setSubmitting(false)
    }
  }

  async function handleCancel() {
    if (!activeJob) return
    try {
      await cancelOptimizationJob(activeJob.id)
      await loadJobDetail(activeJob.id)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to cancel optimization.')
    }
  }

  const sortedTrials = useMemo(() => {
    if (!activeJob) return []
    const rows = [...activeJob.trials]
    rows.sort((a, b) => {
      const aObj = a.objective_score ?? -999999
      const bObj = b.objective_score ?? -999999
      if (sortCol === 'return') {
        return Number(b.metrics?.total_return_pct ?? -9999) - Number(a.metrics?.total_return_pct ?? -9999)
      }
      if (sortCol === 'sharpe') {
        return Number(b.metrics?.sharpe_ratio ?? -9999) - Number(a.metrics?.sharpe_ratio ?? -9999)
      }
      if (sortCol === 'drawdown') {
        return Number(a.metrics?.max_drawdown_pct ?? 9999) - Number(b.metrics?.max_drawdown_pct ?? 9999)
      }
      return bObj - aObj
    })
    return rows
  }, [activeJob, sortCol])

  const bestTrial = useMemo(() => {
    if (!activeJob) return null
    return (
      activeJob.trials.find((t) => t.id === activeJob.best_run_id) ||
      sortedTrials.find((t) => t.status === 'SUCCEEDED') ||
      null
    )
  }, [activeJob, sortedTrials])

  async function handleApplyBest() {
    if (!bestTrial || !projectId) return
    setError(null)
    try {
      const updatedCode = applyBestParamsToSource(strategyCode, bestTrial.params)
      const targetPath = strategyFile?.path || 'strategy.py'
      const saved = await saveProjectFile(projectId, {
        path: targetPath,
        content: updatedCode,
      })
      setStrategyFile(saved)
      setStrategyCode(saved.content)
      setApplyFeedback(
        `Applied best parameters (${Object.entries(bestTrial.params)
          .map(([k, v]) => `${k}=${v}`)
          .join(', ')}) to ${targetPath}.`,
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save parameters to project.')
    }
  }

  const progressPct =
    activeJob && activeJob.total_runs > 0
      ? Math.min(100, Math.round((activeJob.completed_runs / activeJob.total_runs) * 100))
      : 0

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <TopNav activeWorkspaceSection="projects" environment="backtest" />

      <main className="mx-auto max-w-[1440px] space-y-5 px-4 py-6 sm:px-8">
        <header className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <Link
              href={`/lab/${projectId}`}
              className="inline-flex items-center gap-1 text-xs text-[var(--text-muted)] hover:text-[var(--accent-blue)]"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Back to Strategy Lab
            </Link>
            <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold">
              <Sliders className="h-5 w-5 text-[var(--accent-blue)]" />
              Parameter Sweep & Optimizer
            </h1>
            <p className="mt-1 text-sm text-[var(--text-muted)]">
              Sandboxed Grid & seeded Random parameter search with 2D sensitivity heatmaps and live WebSocket progress.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {bestTrial && (
              <button
                type="button"
                onClick={() => void handleApplyBest()}
                className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-emerald)] px-3.5 py-2 text-xs font-semibold text-white hover:opacity-90"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                Apply Best Parameters
              </button>
            )}
            <Link
              href={`/lab/${projectId}`}
              className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 py-2 text-xs font-medium hover:border-[var(--accent-blue)]"
            >
              Open in Lab
            </Link>
          </div>
        </header>

        {error && (
          <div className="rounded-lg border border-[var(--accent-amber)] bg-[var(--bg-surface)] px-4 py-3 text-xs text-[var(--accent-amber)]">
            {error}
          </div>
        )}
        {applyFeedback && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--accent-emerald)] bg-[var(--bg-surface)] px-4 py-3 text-xs text-[var(--accent-emerald)]">
            <span>{applyFeedback}</span>
            <Link href={`/lab/${projectId}`} className="font-semibold underline">
              Verify in Lab →
            </Link>
          </div>
        )}

        <div className="grid gap-5 lg:grid-cols-12">
          <section className="space-y-4 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 lg:col-span-5">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold">Search Space & Engine</h2>
              <span
                className={`rounded border px-2 py-0.5 font-mono text-[11px] tabular-nums ${
                  mode === 'GRID' && estimatedGridCount > 200
                    ? 'border-[var(--accent-crimson)] text-[var(--accent-crimson)]'
                    : 'border-[var(--border-subtle)] text-[var(--text-muted)]'
                }`}
              >
                Est. combinations: {estimatedGridCount}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-3 text-xs">
              <label className="grid gap-1">
                Symbol
                <input
                  value={symbol}
                  onChange={(e) => setSymbol(e.target.value.toUpperCase())}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono"
                />
              </label>
              <label className="grid gap-1">
                Timeframe
                <select
                  value={timeframe}
                  onChange={(e) => setTimeframe(e.target.value as MarketTimeframe)}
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
                Search Mode
                <select
                  value={mode}
                  onChange={(e) => setMode(e.target.value as OptimizationMode)}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
                >
                  <option value="GRID">GRID (Exhaustive &le; 200)</option>
                  <option value="GENETIC">GENETIC (DEAP Evolutionary)</option>
                  <option value="WFM">WFM (Walk-Forward Matrix + SPP)</option>
                  <option value="RANDOM">RANDOM (Seeded Sample)</option>
                </select>
              </label>
              <label className="grid gap-1">
                Objective Metric
                <select
                  value={objective}
                  onChange={(e) => setObjective(e.target.value as OptimizationObjective)}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
                >
                  <option value="sharpe">Sharpe Ratio</option>
                  <option value="calmar">Calmar Ratio</option>
                  <option value="deflated_sharpe">Deflated Sharpe Ratio (DSR)</option>
                  <option value="total_return">Total Return %</option>
                  <option value="profit_factor">Profit Factor</option>
                </select>
              </label>
              <label className="grid gap-1">
                Max Trials
                <input
                  type="number"
                  min={1}
                  max={100}
                  value={maxTrials}
                  onChange={(e) => setMaxTrials(Number(e.target.value) || 1)}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono tabular-nums"
                />
              </label>
              <label className="grid gap-1">
                Commission Model
                <select
                  value={commissionModel}
                  onChange={(e) => setCommissionModel(e.target.value as CommissionModel)}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
                >
                  <option value="binance_spot">binance_spot</option>
                  <option value="binance_perp">binance_perp</option>
                  <option value="kotak_neo_equity">kotak_neo_equity</option>
                  <option value="kotak_neo_fno">kotak_neo_fno</option>
                  <option value="custom">custom</option>
                </select>
              </label>
              <label className="grid gap-1">
                Initial Capital
                <input
                  type="number"
                  value={initialCapital}
                  onChange={(e) => setInitialCapital(Number(e.target.value) || 100000)}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono tabular-nums"
                />
              </label>
              <label className="grid gap-1">
                Slippage (bps) / Comm (%)
                <div className="grid grid-cols-2 gap-1.5">
                  <input
                    type="number"
                    value={slippageBps}
                    onChange={(e) => setSlippageBps(Number(e.target.value) || 0)}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 font-mono tabular-nums"
                  />
                  <input
                    type="number"
                    step="0.01"
                    value={commissionPct}
                    onChange={(e) => setCommissionPct(Number(e.target.value) || 0)}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 font-mono tabular-nums"
                  />
                </div>
              </label>
            </div>

            <div className="space-y-2 border-t border-[var(--border-subtle)] pt-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold">Parameter Ranges ({paramSpecs.length}/5)</span>
                {paramSpecs.length < 5 && (
                  <button
                    type="button"
                    onClick={() =>
                      setParamSpecs((prev) => [
                        ...prev,
                        { name: `param_${prev.length + 1}`, min_val: 1, max_val: 5, step: 1, param_type: 'int' },
                      ])
                    }
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-[11px] hover:border-[var(--accent-blue)]"
                  >
                    <Plus className="h-3 w-3" />
                    Add Parameter
                  </button>
                )}
              </div>

              {paramSpecs.map((spec, idx) => (
                <div
                  key={idx}
                  className="grid grid-cols-12 items-center gap-1.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2 text-[11px]"
                >
                  <input
                    aria-label="Parameter name"
                    value={spec.name}
                    onChange={(e) => updateSpec(idx, { name: e.target.value })}
                    className="col-span-4 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 font-mono"
                    placeholder="name"
                  />
                  <input
                    aria-label="Min value"
                    type="number"
                    step="any"
                    value={spec.min_val}
                    onChange={(e) => updateSpec(idx, { min_val: e.target.value })}
                    className="col-span-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-1.5 py-1 font-mono tabular-nums"
                    placeholder="min"
                  />
                  <input
                    aria-label="Max value"
                    type="number"
                    step="any"
                    value={spec.max_val}
                    onChange={(e) => updateSpec(idx, { max_val: e.target.value })}
                    className="col-span-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-1.5 py-1 font-mono tabular-nums"
                    placeholder="max"
                  />
                  <input
                    aria-label="Step"
                    type="number"
                    step="any"
                    value={spec.step}
                    onChange={(e) => updateSpec(idx, { step: e.target.value })}
                    className="col-span-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-1.5 py-1 font-mono tabular-nums"
                    placeholder="step"
                  />
                  <select
                    aria-label="Parameter type"
                    value={spec.param_type}
                    onChange={(e) => updateSpec(idx, { param_type: e.target.value as 'int' | 'decimal' })}
                    className="col-span-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-1 py-1 text-[10px]"
                  >
                    <option value="int">int</option>
                    <option value="decimal">dec</option>
                  </select>
                  <button
                    type="button"
                    disabled={paramSpecs.length <= 1}
                    onClick={() => setParamSpecs((prev) => prev.filter((_, i) => i !== idx))}
                    aria-label="Remove parameter"
                    className="col-span-1 grid place-items-center text-[var(--text-muted)] hover:text-[var(--accent-crimson)] disabled:opacity-30"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>

            {mode === 'GENETIC' && (
              <div className="grid grid-cols-2 gap-2.5 rounded-lg border border-[var(--accent-cyan)]/35 bg-[var(--bg-canvas)] p-3 text-xs">
                <label className="grid gap-1">
                  <span className="text-[11px] text-[var(--text-muted)]">Population Size</span>
                  <input
                    type="number"
                    min={4}
                    max={40}
                    value={populationSize}
                    onChange={(e) => setPopulationSize(Number(e.target.value) || 8)}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 font-mono tabular-nums"
                  />
                </label>
                <label className="grid gap-1">
                  <span className="text-[11px] text-[var(--text-muted)]">Generations</span>
                  <input
                    type="number"
                    min={1}
                    max={15}
                    value={generations}
                    onChange={(e) => setGenerations(Number(e.target.value) || 3)}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 font-mono tabular-nums"
                  />
                </label>
                <label className="grid gap-1">
                  <span className="text-[11px] text-[var(--text-muted)]">Crossover Rate</span>
                  <input
                    type="number"
                    step="0.05"
                    min={0.1}
                    max={1}
                    value={crossoverRate}
                    onChange={(e) => setCrossoverRate(Number(e.target.value) || 0.7)}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 font-mono tabular-nums"
                  />
                </label>
                <label className="grid gap-1">
                  <span className="text-[11px] text-[var(--text-muted)]">Mutation / Elitism</span>
                  <div className="flex gap-1.5">
                    <input
                      type="number"
                      step="0.05"
                      min={0.01}
                      max={1}
                      value={mutationRate}
                      onChange={(e) => setMutationRate(Number(e.target.value) || 0.25)}
                      className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 font-mono tabular-nums"
                    />
                    <input
                      type="number"
                      min={0}
                      max={5}
                      value={elitism}
                      onChange={(e) => setElitism(Number(e.target.value) || 1)}
                      className="w-16 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 font-mono tabular-nums"
                    />
                  </div>
                </label>
              </div>
            )}

            {mode === 'GRID' && estimatedGridCount > 200 && (
              <p className="rounded border border-[var(--accent-crimson)] bg-[color-mix(in_srgb,var(--accent-crimson)_10%,transparent)] p-2 text-xs text-[var(--accent-crimson)]">
                Warning: Grid size ({estimatedGridCount}) exceeds the 200-trial safety cap. Increase step or switch to RANDOM.
              </p>
            )}

            <div className="flex items-center gap-2 pt-1">
              <button
                type="button"
                disabled={submitting || (mode === 'GRID' && estimatedGridCount > 200)}
                onClick={() => void handleStartOptimization()}
                className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-md bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-[var(--text-on-accent)] hover:opacity-90 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                {submitting ? 'Launching…' : 'Run Optimization'}
              </button>
              {activeJob && (activeJob.status === 'PENDING' || activeJob.status === 'RUNNING') && (
                <button
                  type="button"
                  onClick={() => void handleCancel()}
                  className="inline-flex items-center gap-1 rounded-md border border-[var(--accent-crimson)] px-3 py-2 text-xs font-semibold text-[var(--accent-crimson)]"
                >
                  <Square className="h-3.5 w-3.5" />
                  Cancel
                </button>
              )}
            </div>

            {jobs.length > 0 && (
              <div className="border-t border-[var(--border-subtle)] pt-3">
                <h3 className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  Recent Sweep Jobs
                </h3>
                <div className="mt-2 flex max-h-36 flex-col gap-1 overflow-y-auto">
                  {jobs.map((job) => (
                    <button
                      key={job.id}
                      type="button"
                      onClick={() => void loadJobDetail(job.id, true)}
                      className={`flex items-center justify-between rounded border px-2.5 py-1.5 text-left font-mono text-[11px] ${
                        activeJob?.id === job.id
                          ? 'border-[var(--accent-blue)] bg-[var(--bg-elevated)]'
                          : 'border-[var(--border-subtle)] bg-[var(--bg-canvas)]'
                      }`}
                    >
                      <span>
                        {job.mode} • {job.objective} ({job.symbol})
                      </span>
                      <span className="tabular-nums text-[var(--text-muted)]">
                        {job.completed_runs}/{job.total_runs} • {job.status}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </section>

          <section className="space-y-4 lg:col-span-7">
            {activeJob ? (
              <>
                <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <div className="font-mono">
                      Job <span className="font-semibold">{activeJob.id.slice(0, 8)}</span> •{' '}
                      <span className="text-[var(--accent-blue)]">{activeJob.status}</span>
                    </div>
                    <div className="font-mono tabular-nums text-[var(--text-muted)]">
                      {activeJob.completed_runs}/{activeJob.total_runs} completed ({progressPct}%)
                    </div>
                  </div>
                  <div className="mt-2 h-2 overflow-hidden rounded bg-[var(--bg-elevated)]">
                    <div
                      className="h-full bg-[var(--accent-emerald)] transition-all"
                      style={{ width: `${progressPct}%` }}
                    />
                  </div>
                  {(activeJob.best_dsr !== null && activeJob.best_dsr !== undefined) && (
                    <div className="mt-2 flex flex-wrap items-center gap-3 font-mono text-[11px] tabular-nums">
                      <span className="text-[var(--accent-cyan)]">
                        Overfitting-Adjusted DSR (N={activeJob.completed_runs}):{' '}
                        <strong>{(activeJob.best_dsr * 100).toFixed(1)}%</strong>
                      </span>
                      {activeJob.cscv_pbo && (
                        <span className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-0.5 text-[var(--text-secondary)]">
                          CSCV PBO: <strong>{(activeJob.cscv_pbo.pbo * 100).toFixed(1)}%</strong> ({activeJob.cscv_pbo.verdict})
                        </span>
                      )}
                      {activeJob.spp_summary && activeJob.spp_summary.sample_count > 0 && (
                        <button
                          type="button"
                          onClick={() => setSppDrawerOpen(true)}
                          className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-0.5 text-[var(--accent-blue)] hover:border-[var(--accent-blue)]"
                        >
                          <ShieldCheck className="h-3 w-3" />
                          SPP Stability: {activeJob.spp_summary.stability_score.toFixed(0)}/100 ({activeJob.spp_summary.verdict})
                        </button>
                      )}
                      {activeJob.dispatch_mode && (
                        <span className="text-[10px] uppercase text-[var(--text-muted)]">
                          Queue: {activeJob.dispatch_mode}
                        </span>
                      )}
                    </div>
                  )}
                </div>

                {activeJob.walk_forward_matrix && (
                  <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <h2 className="flex items-center gap-1.5 text-sm font-semibold">
                          <Layers className="h-4 w-4 text-[var(--accent-blue)]" />
                          Walk-Forward Stability Matrix
                        </h2>
                        <p className="mt-0.5 font-mono text-[11px] tabular-nums text-[var(--text-muted)]">
                          Pass Rate: {activeJob.walk_forward_matrix.pass_rate_pct.toFixed(1)}% ({activeJob.walk_forward_matrix.passed_cells}/{activeJob.walk_forward_matrix.evaluated_cells} cells) &bull; Avg WFE: {activeJob.walk_forward_matrix.avg_wfe_pct.toFixed(1)}% &bull; Stability: {activeJob.walk_forward_matrix.stability_score.toFixed(1)}/100
                        </p>
                      </div>
                      <span
                        className={`rounded border px-2 py-0.5 font-mono text-[11px] font-semibold ${
                          activeJob.walk_forward_matrix.verdict === 'PASS'
                            ? 'border-[var(--accent-emerald)] text-[var(--accent-emerald)]'
                            : activeJob.walk_forward_matrix.verdict === 'MARGINAL'
                              ? 'border-[var(--accent-amber)] text-[var(--accent-amber)]'
                              : 'border-[var(--accent-crimson)] text-[var(--accent-crimson)]'
                        }`}
                      >
                        {activeJob.walk_forward_matrix.verdict}
                      </span>
                    </div>
                    <div className="mt-3 overflow-x-auto">
                      <table className="w-full border-collapse font-mono text-[11px] tabular-nums">
                        <thead>
                          <tr>
                            <th className="border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1.5 text-left text-[var(--text-muted)]">
                              Folds \ OOS %
                            </th>
                            {activeJob.walk_forward_matrix.oos_ratios.map((ratio) => (
                              <th
                                key={ratio}
                                className="border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1.5 text-center text-[var(--text-muted)]"
                              >
                                {Math.round(ratio * 100)}% OOS
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {activeJob.walk_forward_matrix.windows.map((win) => (
                            <tr key={win}>
                              <td className="border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1.5 font-semibold">
                                {win} Windows
                              </td>
                              {activeJob.walk_forward_matrix?.oos_ratios.map((ratio) => {
                                const cell = activeJob.walk_forward_matrix?.cells.find(
                                  (c) => c.windows === win && Math.abs(c.oos_ratio - ratio) < 0.02,
                                )
                                if (!cell || cell.skipped) {
                                  return (
                                    <td
                                      key={`${win}-${ratio}`}
                                      className="border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-center text-[var(--text-muted)]"
                                    >
                                      N/A
                                    </td>
                                  )
                                }
                                return (
                                  <td
                                    key={`${win}-${ratio}`}
                                    className="border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-1 text-center"
                                  >
                                    <button
                                      type="button"
                                      onClick={() => setSelectedWfmCell(cell)}
                                      className={`w-full rounded border px-2 py-1 text-left transition-colors ${
                                        cell.passed
                                          ? 'border-[var(--accent-emerald)] bg-[var(--bg-elevated)] text-[var(--accent-emerald)] hover:opacity-85'
                                          : 'border-[var(--accent-crimson)] bg-[var(--bg-elevated)] text-[var(--accent-crimson)] hover:opacity-85'
                                      }`}
                                    >
                                      <div className="font-semibold">WFE {cell.avg_wfe_pct.toFixed(0)}%</div>
                                      <div className="text-[10px] text-[var(--text-secondary)]">
                                        OOS Sh {cell.avg_oos_sharpe.toFixed(2)} &bull; {cell.cumulative_oos_return_pct >= 0 ? '+' : ''}
                                        {cell.cumulative_oos_return_pct.toFixed(1)}%
                                      </div>
                                    </button>
                                  </td>
                                )
                              })}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}

                {activeJob.convergence && activeJob.convergence.length > 0 && (
                  <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                    <h2 className="text-sm font-semibold">
                      DEAP Generation Fitness Convergence
                    </h2>
                    <div className="mt-3 grid gap-2 sm:grid-cols-3">
                      {activeJob.convergence.map((pt) => (
                        <div
                          key={pt.generation}
                          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-xs tabular-nums"
                        >
                          <div className="text-[10px] text-[var(--text-muted)]">
                            GEN {pt.generation} ({pt.evaluated} unique evals)
                          </div>
                          <div className="mt-0.5 flex items-center justify-between">
                            <span className="text-[var(--accent-emerald)]">
                              Best: {pt.best_score.toFixed(3)}
                            </span>
                            <span className="text-[var(--text-muted)]">
                              Avg: {pt.avg_score.toFixed(3)}
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {activeJob.heatmap &&
                  activeJob.heatmap.x_values.length > 0 &&
                  activeJob.heatmap.y_values.length > 0 && (
                    <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                      <h2 className="text-sm font-semibold">
                        2D Sensitivity Heatmap ({activeJob.heatmap.x_param} vs {activeJob.heatmap.y_param})
                      </h2>
                      <div className="mt-3 overflow-x-auto">
                        <table className="border-collapse font-mono text-[11px] tabular-nums">
                          <thead>
                            <tr>
                              <th className="border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1.5 text-[var(--text-muted)]">
                                {activeJob.heatmap.y_param} \ {activeJob.heatmap.x_param}
                              </th>
                              {activeJob.heatmap.x_values.map((xv) => (
                                <th
                                  key={String(xv)}
                                  className="border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1.5"
                                >
                                  {xv}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {activeJob.heatmap.y_values.map((yv) => (
                              <tr key={String(yv)}>
                                <th className="border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1.5 text-left">
                                  {yv}
                                </th>
                                {activeJob.heatmap?.x_values.map((xv) => {
                                  const cell = activeJob.heatmap?.cells.find(
                                    (c) => c.x === xv && c.y === yv,
                                  )
                                  const positive = (cell?.score ?? 0) >= 0
                                  const intensity = cell
                                    ? Math.min(45, Math.max(10, Math.round(Math.abs(cell.score) * 14)))
                                    : 0
                                  return (
                                    <td
                                      key={`${xv}-${yv}`}
                                      onClick={() => {
                                        const found = activeJob.trials.find((t) => t.id === cell?.trial_id)
                                        if (found) setSelectedTrial(found)
                                      }}
                                      className="cursor-pointer border border-[var(--border-subtle)] px-2.5 py-1.5 text-center transition hover:ring-1 hover:ring-[var(--accent-blue)]"
                                      style={{
                                        backgroundColor: cell
                                          ? `color-mix(in srgb, ${
                                              positive ? 'var(--accent-emerald)' : 'var(--accent-crimson)'
                                            } ${intensity}%, var(--bg-surface))`
                                          : undefined,
                                      }}
                                    >
                                      {cell ? cell.score.toFixed(2) : '—'}
                                    </td>
                                  )
                                })}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}

                <div className="overflow-x-auto rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] px-4 py-2.5">
                    <h2 className="text-sm font-semibold">Trial Leaderboard ({sortedTrials.length})</h2>
                    <select
                      aria-label="Sort optimization trials"
                      value={sortCol}
                      onChange={(e) =>
                        setSortCol(e.target.value as 'objective' | 'return' | 'sharpe' | 'drawdown')
                      }
                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs"
                    >
                      <option value="objective">Sort: Objective Score</option>
                      <option value="return">Sort: Total Return %</option>
                      <option value="sharpe">Sort: Sharpe Ratio</option>
                      <option value="drawdown">Sort: Lowest Max DD</option>
                    </select>
                  </div>
                  <table className="w-full min-w-[680px] border-collapse text-left text-xs">
                    <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                      <tr>
                        <th className="px-3 py-2">#</th>
                        <th className="px-3 py-2">Parameters</th>
                        <th className="px-3 py-2 text-right">Objective</th>
                        <th className="px-3 py-2 text-right">Return %</th>
                        <th className="px-3 py-2 text-right">Sharpe</th>
                        <th className="px-3 py-2 text-right">Max DD %</th>
                        <th className="px-3 py-2 text-right">Logs</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border-subtle)]">
                      {sortedTrials.map((trial, rank) => {
                        const isBest = trial.id === activeJob.best_run_id
                        const ret = trial.metrics?.total_return_pct
                        const sharpe = trial.metrics?.sharpe_ratio
                        const dd = trial.metrics?.max_drawdown_pct
                        return (
                          <tr
                            key={trial.id}
                            className={`hover:bg-[var(--bg-elevated)] ${
                              isBest ? 'bg-[color-mix(in_srgb,var(--accent-emerald)_8%,transparent)]' : ''
                            }`}
                          >
                            <td className="px-3 py-2 font-mono tabular-nums">
                              {isBest ? (
                                <span className="inline-flex items-center gap-1 font-semibold text-[var(--accent-emerald)]">
                                  <Award className="h-3.5 w-3.5" />
                                  #{rank + 1}
                                </span>
                              ) : (
                                `#${rank + 1}`
                              )}
                            </td>
                            <td className="px-3 py-2 font-mono text-[11px]">
                              {Object.entries(trial.params)
                                .map(([k, v]) => `${k}=${v}`)
                                .join(', ')}
                            </td>
                            <td className="px-3 py-2 text-right font-mono font-semibold tabular-nums">
                              {trial.objective_score !== null && trial.objective_score !== undefined
                                ? trial.objective_score.toFixed(3)
                                : trial.status}
                            </td>
                            <td
                              className={`px-3 py-2 text-right font-mono tabular-nums ${
                                typeof ret === 'number' && ret >= 0
                                  ? 'text-[var(--accent-emerald)]'
                                  : 'text-[var(--accent-crimson)]'
                              }`}
                            >
                              {typeof ret === 'number' ? `${ret >= 0 ? '+' : ''}${ret.toFixed(2)}%` : '—'}
                            </td>
                            <td className="px-3 py-2 text-right font-mono tabular-nums">
                              {typeof sharpe === 'number' ? sharpe.toFixed(2) : '—'}
                            </td>
                            <td className="px-3 py-2 text-right font-mono tabular-nums">
                              {typeof dd === 'number' ? `${dd.toFixed(2)}%` : '—'}
                            </td>
                            <td className="px-3 py-2 text-right">
                              <button
                                type="button"
                                onClick={() => setSelectedTrial(trial)}
                                className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-0.5 text-[11px] hover:border-[var(--accent-blue)]"
                              >
                                <Terminal className="h-3 w-3" />
                                Inspect
                              </button>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>

                {selectedTrial && (
                  <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="font-mono text-xs font-semibold">
                        Trial #{selectedTrial.trial_idx + 1} Logs ({JSON.stringify(selectedTrial.params)})
                      </h3>
                      <button
                        type="button"
                        onClick={() => setSelectedTrial(null)}
                        className="text-xs text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                      >
                        Close
                      </button>
                    </div>
                    {selectedTrial.error && (
                      <p className="mt-2 rounded border border-[var(--accent-crimson)] p-2 font-mono text-xs text-[var(--accent-crimson)]">
                        {selectedTrial.error}
                      </p>
                    )}
                    <pre className="mt-2 max-h-48 overflow-y-auto rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono text-[11px] text-[var(--text-muted)]">
                      {selectedTrial.logs.length > 0
                        ? selectedTrial.logs.join('\n')
                        : 'No strategy print/context logs emitted during this trial.'}
                    </pre>
                  </div>
                )}
              </>
            ) : (
              <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center text-sm text-[var(--text-muted)]">
                Configure parameter ranges on the left and click <strong>Run Optimization</strong> to sweep strategy variants concurrently.
              </div>
            )}
          </section>
        </div>
      </main>

      <SlideOverDrawer
        open={Boolean(selectedWfmCell)}
        title={
          selectedWfmCell
            ? `WFM Fold Breakdown (${selectedWfmCell.windows} Windows @ ${Math.round(selectedWfmCell.oos_ratio * 100)}% OOS)`
            : 'Walk-Forward Fold Details'
        }
        subtitle={
          selectedWfmCell
            ? `IS ${selectedWfmCell.is_bars} bars / OOS ${selectedWfmCell.oos_bars} bars • Avg WFE ${selectedWfmCell.avg_wfe_pct.toFixed(1)}%`
            : undefined
        }
        onClose={() => setSelectedWfmCell(null)}
        width="lg"
      >
        {selectedWfmCell && (
          <div className="space-y-4">
            <div className="grid grid-cols-3 gap-3 font-mono text-xs tabular-nums">
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
                <div className="text-[10px] text-[var(--text-muted)]">AVG IS SHARPE</div>
                <div className="mt-1 text-sm font-semibold">{selectedWfmCell.avg_is_sharpe.toFixed(3)}</div>
              </div>
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
                <div className="text-[10px] text-[var(--text-muted)]">AVG OOS SHARPE</div>
                <div className="mt-1 text-sm font-semibold">{selectedWfmCell.avg_oos_sharpe.toFixed(3)}</div>
              </div>
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
                <div className="text-[10px] text-[var(--text-muted)]">CUMULATIVE OOS</div>
                <div
                  className={`mt-1 text-sm font-semibold ${
                    selectedWfmCell.cumulative_oos_return_pct >= 0
                      ? 'text-[var(--accent-emerald)]'
                      : 'text-[var(--accent-crimson)]'
                  }`}
                >
                  {selectedWfmCell.cumulative_oos_return_pct >= 0 ? '+' : ''}
                  {selectedWfmCell.cumulative_oos_return_pct.toFixed(2)}%
                </div>
              </div>
            </div>

            <div className="overflow-x-auto rounded border border-[var(--border-subtle)]">
              <table className="w-full border-collapse font-mono text-xs tabular-nums">
                <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] text-[11px] text-[var(--text-muted)]">
                  <tr>
                    <th className="px-3 py-2 text-left">Fold</th>
                    <th className="px-3 py-2 text-left">Selected Params</th>
                    <th className="px-3 py-2 text-right">IS Sharpe</th>
                    <th className="px-3 py-2 text-right">OOS Sharpe</th>
                    <th className="px-3 py-2 text-right">OOS Ret</th>
                    <th className="px-3 py-2 text-right">WFE</th>
                  </tr>
                </thead>
                <tbody>
                  {selectedWfmCell.folds.map((f) => (
                    <tr key={f.fold} className="border-b border-[var(--border-subtle)] last:border-b-0">
                      <td className="px-3 py-2 font-semibold">Fold #{f.fold}</td>
                      <td className="px-3 py-2 text-[11px]">
                        {Object.entries(f.best_params)
                          .map(([k, v]) => `${k}=${v}`)
                          .join(', ')}
                      </td>
                      <td className="px-3 py-2 text-right">{f.is_sharpe.toFixed(2)}</td>
                      <td className="px-3 py-2 text-right">{f.oos_sharpe.toFixed(2)}</td>
                      <td
                        className={`px-3 py-2 text-right ${
                          f.oos_return_pct >= 0 ? 'text-[var(--accent-emerald)]' : 'text-[var(--accent-crimson)]'
                        }`}
                      >
                        {f.oos_return_pct >= 0 ? '+' : ''}
                        {f.oos_return_pct.toFixed(2)}%
                      </td>
                      <td className="px-3 py-2 text-right font-semibold">{f.wfe_pct.toFixed(1)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </SlideOverDrawer>

      <SlideOverDrawer
        open={sppDrawerOpen && Boolean(activeJob?.spp_summary)}
        title="System-Parameter Permutations (SPP) & CSCV PBO"
        subtitle="Parameter neighborhood stability, cliff retention, and sensitivity dispersion"
        onClose={() => setSppDrawerOpen(false)}
        width="lg"
      >
        {activeJob?.spp_summary && (
          <div className="space-y-4 font-mono text-xs tabular-nums">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
                <div className="text-[10px] text-[var(--text-muted)]">STABILITY SCORE</div>
                <div className="mt-1 text-base font-semibold">
                  {activeJob.spp_summary.stability_score.toFixed(1)}/100
                </div>
              </div>
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
                <div className="text-[10px] text-[var(--text-muted)]">MEDIAN / BEST</div>
                <div className="mt-1 text-base font-semibold">
                  {activeJob.spp_summary.median_score.toFixed(2)} / {activeJob.spp_summary.best_score.toFixed(2)}
                </div>
              </div>
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
                <div className="text-[10px] text-[var(--text-muted)]">NEIGHBOR RETENTION</div>
                <div className="mt-1 text-base font-semibold">
                  {activeJob.spp_summary.neighborhood_retention_pct.toFixed(1)}%
                </div>
              </div>
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
                <div className="text-[10px] text-[var(--text-muted)]">P10 / P90 SPREAD</div>
                <div className="mt-1 text-base font-semibold">
                  {activeJob.spp_summary.p10_score.toFixed(2)} .. {activeJob.spp_summary.p90_score.toFixed(2)}
                </div>
              </div>
            </div>

            {activeJob.cscv_pbo && (
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
                <div className="text-[10px] uppercase text-[var(--text-muted)]">
                  CSCV Combinatorial Symmetric Cross-Validation ({activeJob.cscv_pbo.combinations_evaluated} splits across {activeJob.cscv_pbo.num_slices} slices)
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-4">
                  <span>
                    PBO: <strong>{(activeJob.cscv_pbo.pbo * 100).toFixed(1)}%</strong>
                  </span>
                  <span>
                    Median Logit &omega;: <strong>{activeJob.cscv_pbo.median_logit.toFixed(3)}</strong>
                  </span>
                  <span className="font-semibold text-[var(--accent-blue)]">{activeJob.cscv_pbo.verdict}</span>
                </div>
              </div>
            )}

            {activeJob.spp_summary.param_sensitivity.length > 0 && (
              <div className="overflow-x-auto rounded border border-[var(--border-subtle)]">
                <table className="w-full border-collapse">
                  <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] text-[11px] text-[var(--text-muted)]">
                    <tr>
                      <th className="px-3 py-2 text-left">Parameter</th>
                      <th className="px-3 py-2 text-right">Best Value</th>
                      <th className="px-3 py-2 text-right">Levels Tested</th>
                      <th className="px-3 py-2 text-right">Score Spread</th>
                    </tr>
                  </thead>
                  <tbody>
                    {activeJob.spp_summary.param_sensitivity.map((item) => (
                      <tr key={item.param} className="border-b border-[var(--border-subtle)] last:border-b-0">
                        <td className="px-3 py-2 font-semibold">{item.param}</td>
                        <td className="px-3 py-2 text-right">{String(item.best_value ?? '—')}</td>
                        <td className="px-3 py-2 text-right">{item.distinct_values}</td>
                        <td className="px-3 py-2 text-right">{item.score_spread.toFixed(4)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </SlideOverDrawer>
    </div>
  )
}
