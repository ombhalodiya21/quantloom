'use client'

import { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  BrainCircuit,
  CheckCircle2,
  Code2,
  Play,
  Rocket,
  ShieldAlert,
  Sparkles,
  XCircle,
} from 'lucide-react'
import { streamAiStrategist } from '@/lib/api'
import { OptionsDsrPanel } from '../quant/OptionsDsrPanel'
import type {
  AiLlmProvider,
  AiStrategistProgressEvent,
  AiStrategistResponse,
  AiStrategyFamily,
  CommissionModel,
  MarketProviderName,
  MarketTimeframe,
} from '@/lib/types'

interface AiStrategistPanelProps {
  symbol: string
  timeframe: MarketTimeframe
  provider: MarketProviderName
  initialCapital: number
  slippageBps: number
  commissionModel: CommissionModel
  commissionPct: number
  killSwitchEngaged: boolean
  onLoadIntoIde: (code: string) => void
  onRunFullBacktest: (code: string) => void
  onDeployPaper: (code: string) => void
}

export function AiStrategistPanel({
  symbol,
  timeframe,
  provider,
  initialCapital,
  slippageBps,
  commissionModel,
  commissionPct,
  killSwitchEngaged,
  onLoadIntoIde,
  onRunFullBacktest,
  onDeployPaper,
}: AiStrategistPanelProps) {
  const [prompt, setPrompt] = useState(
    'Build an institutional strategy with strict ATR stop-loss, take-profit, and <= 1% risk per trade.',
  )
  const [family, setFamily] = useState<AiStrategyFamily>('auto')
  const [llmProvider, setLlmProvider] = useState<AiLlmProvider>('offline')
  const [llmApiKey, setLlmApiKey] = useState('')
  const [llmModel, setLlmModel] = useState('')
  const [ollamaUrl, setOllamaUrl] = useState('http://localhost:11434')
  const [riskPerTradePct, setRiskPerTradePct] = useState(1.0)
  const [maxDrawdownCapPct, setMaxDrawdownCapPct] = useState(15.0)
  const [barLimit, setBarLimit] = useState(900)

  const [running, setRunning] = useState(false)
  const [progress, setProgress] = useState<AiStrategistProgressEvent | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [report, setReport] = useState<AiStrategistResponse | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  useEffect(() => {
    return () => {
      abortRef.current?.abort()
    }
  }, [])

  const runPipeline = async (relaxed = false) => {
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller

    setRunning(true)
    setError(null)
    setProgress({ stage: 'init', pct: 4, detail: `Initializing 4-Gate validation for ${symbol}...` })

    try {
      const result = await streamAiStrategist(
        {
          symbol,
          timeframe,
          provider,
          family,
          prompt,
          llm_provider: llmProvider,
          llm_api_key: llmApiKey.trim() || undefined,
          llm_model: llmModel.trim() || undefined,
          ollama_url: llmProvider === 'ollama' ? ollamaUrl.trim() : undefined,
          initial_capital: initialCapital,
          risk_per_trade_pct: riskPerTradePct,
          max_drawdown_cap_pct: maxDrawdownCapPct,
          slippage_bps: slippageBps,
          commission_model: commissionModel,
          commission_pct: commissionPct,
          relaxed,
          limit: barLimit,
        },
        (evt) => setProgress(evt),
        controller.signal,
      )
      setReport(result)
    } catch (err) {
      if ((err as Error)?.name === 'AbortError') return
      setError(err instanceof Error ? err.message : 'AI Strategist validation failed.')
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col overflow-y-auto bg-[var(--ql-bg)] p-4">
      {/* Header */}
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ql-border)] pb-3">
        <div className="flex items-center gap-2">
          <BrainCircuit className="h-5 w-5 text-[var(--accent-blue)]" />
          <div>
            <h2 className="text-sm font-semibold text-[var(--ql-text)]">
              QuantLoom AI Strategist &amp; 4-Gate Anti-Overfitting Validator
            </h2>
            <p className="text-[11px] text-[var(--ql-muted)]">
              Walk-Forward (70/30 × 4 Windows) • 1.5x Friction Stress • 1,000x Monte Carlo • Edge
              Scorecard
            </p>
          </div>
        </div>
        <span className="rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2 py-0.5 font-mono text-[11px] text-[var(--ql-accent-text)]">
          {symbol} • {timeframe} • {commissionModel}
        </span>
      </div>

      {/* Config Form */}
      <div className="mb-4 grid gap-3 rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface)] p-3">
        <div className="grid gap-3 md:grid-cols-3">
          <label className="block text-[11px] text-[var(--ql-muted)]">
            <span className="mb-1 block font-medium text-[var(--ql-text)]">Strategy Family</span>
            <select
              value={family}
              onChange={(e) => setFamily(e.target.value as AiStrategyFamily)}
              className="w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 text-xs text-[var(--ql-text)]"
            >
              <option value="auto">Auto-Infer from Goal</option>
              <option value="regime_trend">Regime-Filtered Trend Following</option>
              <option value="volatility_mean_reversion">Volatility-Adjusted Mean Reversion</option>
              <option value="compression_breakout">Volatility-Compression Breakout</option>
              <option value="multifactor_vol_target">Multi-Factor Momentum + Vol Target</option>
            </select>
          </label>

          <label className="block text-[11px] text-[var(--ql-muted)]">
            <span className="mb-1 block font-medium text-[var(--ql-text)]">Generator Mode</span>
            <select
              value={llmProvider}
              onChange={(e) => setLlmProvider(e.target.value as AiLlmProvider)}
              className="w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 text-xs text-[var(--ql-text)]"
            >
              <option value="offline">Mode B: $0 Offline Quantitative Synthesizer</option>
              <option value="gemini">Mode A: BYOK Google Gemini (Free Tier)</option>
              <option value="openrouter">Mode A: BYOK OpenRouter</option>
              <option value="ollama">Mode A: Local Ollama ($0)</option>
            </select>
          </label>

          <label className="block text-[11px] text-[var(--ql-muted)]">
            <span className="mb-1 block font-medium text-[var(--ql-text)]">Historical Bars</span>
            <select
              value={barLimit}
              onChange={(e) => setBarLimit(Number(e.target.value))}
              className="w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 font-mono text-xs text-[var(--ql-text)]"
            >
              <option value={600}>600 bars</option>
              <option value={900}>900 bars (Recommended)</option>
              <option value={1000}>1,000 bars (Max WFO Depth)</option>
            </select>
          </label>
        </div>

        {llmProvider !== 'offline' && (
          <div className="grid gap-3 rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] p-2.5 md:grid-cols-2">
            {llmProvider === 'ollama' ? (
              <label className="block text-[11px] text-[var(--ql-muted)]">
                <span className="mb-1 block font-medium text-[var(--ql-text)]">Ollama URL</span>
                <input
                  type="text"
                  value={ollamaUrl}
                  onChange={(e) => setOllamaUrl(e.target.value)}
                  placeholder="http://localhost:11434"
                  className="w-full rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2.5 py-1 font-mono text-xs text-[var(--ql-text)]"
                />
              </label>
            ) : (
              <label className="block text-[11px] text-[var(--ql-muted)]">
                <span className="mb-1 block font-medium text-[var(--ql-text)]">
                  BYOK API Key (session memory only, optional if env set)
                </span>
                <input
                  type="password"
                  value={llmApiKey}
                  onChange={(e) => setLlmApiKey(e.target.value)}
                  placeholder={llmProvider === 'gemini' ? 'AIza...' : 'sk-or-v1-...'}
                  className="w-full rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2.5 py-1 font-mono text-xs text-[var(--ql-text)]"
                />
              </label>
            )}

            <label className="block text-[11px] text-[var(--ql-muted)]">
              <span className="mb-1 block font-medium text-[var(--ql-text)]">Model Override</span>
              <input
                type="text"
                value={llmModel}
                onChange={(e) => setLlmModel(e.target.value)}
                placeholder={
                  llmProvider === 'gemini'
                    ? 'gemini-2.0-flash'
                    : llmProvider === 'ollama'
                      ? 'qwen2.5-coder:7b'
                      : 'google/gemini-2.0-flash-exp:free'
                }
                className="w-full rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2.5 py-1 font-mono text-xs text-[var(--ql-text)]"
              />
            </label>
          </div>
        )}

        <div className="grid gap-3 md:grid-cols-3">
          <label className="block text-[11px] text-[var(--ql-muted)] md:col-span-1">
            <span className="mb-1 block font-medium text-[var(--ql-text)]">
              Target Risk / Trade (%)
            </span>
            <input
              type="number"
              step={0.25}
              min={0.25}
              max={2.0}
              value={riskPerTradePct}
              onChange={(e) => setRiskPerTradePct(Number(e.target.value))}
              className="w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 font-mono text-xs text-[var(--ql-text)]"
            />
          </label>

          <label className="block text-[11px] text-[var(--ql-muted)] md:col-span-1">
            <span className="mb-1 block font-medium text-[var(--ql-text)]">
              Max Drawdown Cap (%)
            </span>
            <input
              type="number"
              step={1}
              min={2}
              max={50}
              value={maxDrawdownCapPct}
              onChange={(e) => setMaxDrawdownCapPct(Number(e.target.value))}
              className="w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 font-mono text-xs text-[var(--ql-text)]"
            />
          </label>

          <div className="flex items-end gap-2">
            <button
              type="button"
              disabled={running}
              onClick={() => runPipeline(false)}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded bg-[var(--accent-blue)] px-3 py-2 text-xs font-semibold text-[var(--text-on-accent)] transition hover:bg-[var(--accent-blue)] disabled:cursor-not-allowed disabled:opacity-60"
            >
              <Sparkles className="h-3.5 w-3.5" />
              <span>{running ? 'Validating 4 Gates...' : 'Generate & Validate Strategy'}</span>
            </button>
            {running && (
              <button
                type="button"
                onClick={() => abortRef.current?.abort()}
                className="rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-2 text-xs text-[var(--ql-muted)] hover:text-[var(--ql-text)]"
              >
                Cancel
              </button>
            )}
          </div>
        </div>

        <label className="block text-[11px] text-[var(--ql-muted)]">
          <span className="mb-1 block font-medium text-[var(--ql-text)]">
            Natural-Language Quant Goal
          </span>
          <textarea
            rows={2}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            className="w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 text-xs text-[var(--ql-text)]"
          />
        </label>
      </div>

      {/* Live Gate Progress Bar */}
      {running && progress && (
        <div className="mb-4 rounded-lg border border-[color-mix(in_srgb,var(--accent-blue)_40%,transparent)] bg-[color-mix(in_srgb,var(--accent-blue)_10%,transparent)] p-3">
          <div className="mb-1.5 flex items-center justify-between text-xs">
            <span className="font-semibold text-[var(--ql-text)]">{progress.detail}</span>
            <span className="font-mono text-[var(--accent-cyan)]">{progress.pct}%</span>
          </div>
          <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--ql-bg)]">
            <div
              className="h-full bg-[var(--accent-blue)] transition-all duration-300"
              style={{ width: `${Math.max(5, Math.min(100, progress.pct))}%` }}
            />
          </div>
        </div>
      )}

      {error && (
        <div className="mb-4 flex items-start gap-2 rounded-lg border border-[color-mix(in_srgb,var(--accent-amber)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)] p-3 text-xs text-[var(--ql-warn-text)]">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <p className="font-semibold">Validation Error</p>
            <p className="mt-0.5">{error}</p>
          </div>
        </div>
      )}

      {/* Institutional Scorecard Result */}
      {report && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface)] p-3">
            <div className="flex items-center gap-2.5">
              {report.verdict === 'PAPER-READY' ? (
                <CheckCircle2 className="h-5 w-5 text-[var(--accent-cyan)]" />
              ) : (
                <ShieldAlert className="h-5 w-5 text-[var(--accent-amber)]" />
              )}
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className={`rounded px-2 py-0.5 font-mono text-xs font-bold ${
                      report.verdict === 'PAPER-READY'
                        ? 'bg-[color-mix(in_srgb,var(--accent-cyan)_20%,transparent)] text-[var(--ql-accent-text)]'
                        : 'bg-[color-mix(in_srgb,var(--accent-amber)_20%,transparent)] text-[var(--ql-warn-text)]'
                    }`}
                  >
                    {report.verdict}
                  </span>
                  <span className="text-sm font-semibold text-[var(--ql-text)]">
                    {report.strategy_name}
                  </span>
                </div>
                <p className="mt-0.5 text-[11px] text-[var(--ql-muted)]">
                  {report.generation_mode} • {report.rationale}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => onLoadIntoIde(report.code)}
                className="inline-flex items-center gap-1 rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 text-xs font-medium text-[var(--ql-text)] hover:border-[var(--accent-blue)]"
              >
                <Code2 className="h-3.5 w-3.5" />
                <span>Load Code into IDE</span>
              </button>
              <button
                type="button"
                disabled={killSwitchEngaged}
                onClick={() => onRunFullBacktest(report.code)}
                className="inline-flex items-center gap-1 rounded bg-[var(--accent-blue)] px-2.5 py-1.5 text-xs font-medium text-[var(--text-on-accent)] hover:bg-[var(--accent-blue)] disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                <span>Run Full Backtest</span>
              </button>
              <button
                type="button"
                disabled={killSwitchEngaged}
                onClick={() => onDeployPaper(report.code)}
                title="Deploys strictly to Paper Trading Sandbox (never auto-deploys Live funds)"
                className="inline-flex items-center gap-1 rounded border border-[color-mix(in_srgb,var(--accent-cyan)_60%,transparent)] bg-[color-mix(in_srgb,var(--accent-cyan)_15%,transparent)] px-2.5 py-1.5 text-xs font-semibold text-[var(--ql-accent-text)] hover:bg-[color-mix(in_srgb,var(--accent-cyan)_25%,transparent)] disabled:opacity-50"
              >
                <Rocket className="h-3.5 w-3.5" />
                <span>Deploy to Paper Trading</span>
              </button>
            </div>
          </div>

          {/* Metrics Grid */}
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-5">
            {[
              { label: 'OOS Win Rate', val: `${report.oos_win_rate_pct.toFixed(1)}%` },
              {
                label: 'Expectancy / Trade',
                val: `$${report.oos_expectancy_usd.toFixed(2)}`,
              },
              { label: 'Profit Factor', val: report.oos_profit_factor.toFixed(2) },
              { label: 'OOS Sharpe / Sortino', val: `${report.oos_sharpe_ratio.toFixed(2)} / ${report.oos_sortino_ratio.toFixed(2)}` },
              ...(typeof report.oos_deflated_sharpe_ratio === 'number'
                ? [
                    {
                      label: 'Deflated Sharpe (DSR)',
                      val: `${(report.oos_deflated_sharpe_ratio * 100).toFixed(1)}% (${
                        report.oos_dsr_passes_95 ? 'PASS >= 95%' : 'BIAS RISK'
                      })`,
                    },
                  ]
                : []),
              { label: 'OOS Trades', val: String(report.oos_trade_count) },
              { label: 'WFO Efficiency', val: report.wfo_efficiency.toFixed(2) },
              { label: 'OOS Stressed Return', val: `${report.oos_total_return_pct >= 0 ? '+' : ''}${report.oos_total_return_pct.toFixed(2)}%` },
              { label: 'OOS Max Drawdown', val: `-${report.oos_max_drawdown_pct.toFixed(2)}%` },
              { label: 'MC 95% Drawdown', val: `-${report.mc_drawdown_95_pct.toFixed(2)}%` },
              { label: 'MC Ruin Probability', val: `${report.mc_probability_of_ruin_pct.toFixed(1)}%` },
            ].map((item) => (
              <div
                key={item.label}
                className="rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2.5 py-2"
              >
                <div className="text-[10px] uppercase tracking-wide text-[var(--ql-muted)]">
                  {item.label}
                </div>
                <div className="mt-0.5 font-mono text-xs font-semibold text-[var(--ql-text)]">
                  {item.val}
                </div>
              </div>
            ))}
          </div>

          {/* 5 Statistical Gate Breakdown */}
          <div className="rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface)] p-3">
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-[var(--ql-muted)]">
              4-Gate Verification Breakdown
            </h3>
            <div className="space-y-2">
              {report.gates.map((gate) => (
                <div
                  key={gate.gate_id}
                  className="flex flex-col justify-between gap-1 rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] p-2 text-xs sm:flex-row sm:items-center"
                >
                  <div className="flex items-start gap-2">
                    {gate.status === 'PASS' ? (
                      <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--accent-cyan)]" />
                    ) : (
                      <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--accent-amber)]" />
                    )}
                    <div>
                      <div className="font-medium text-[var(--ql-text)]">{gate.label}</div>
                      <div className="text-[11px] text-[var(--ql-muted)]">{gate.explanation}</div>
                    </div>
                  </div>
                  <div className="shrink-0 font-mono text-[11px] sm:text-right">
                    <div
                      className={
                        gate.status === 'PASS'
                          ? 'font-semibold text-[var(--ql-accent-text)]'
                          : 'font-semibold text-[var(--ql-warn-text)]'
                      }
                    >
                      {gate.observed}
                    </div>
                    <div className="text-[10px] text-[var(--ql-muted)]">Req: {gate.threshold}</div>
                  </div>
                </div>
              ))}
            </div>

            {report.suggestions.length > 0 && (
              <div className="mt-3 rounded border border-[color-mix(in_srgb,var(--accent-amber)_40%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)] p-2.5 text-xs">
                <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-[var(--ql-warn-text)]">
                    Diagnostic Notes &amp; Parameter Tuning
                  </span>
                  <button
                    type="button"
                    disabled={running}
                    onClick={() => runPipeline(true)}
                    className="rounded border border-[color-mix(in_srgb,var(--accent-amber)_60%,transparent)] bg-[var(--ql-surface)] px-2 py-0.5 text-[11px] font-semibold text-[var(--ql-warn-text)] hover:bg-[color-mix(in_srgb,var(--accent-amber)_20%,transparent)]"
                  >
                    Re-Run with Relaxed Entry Thresholds
                  </button>
                </div>
                <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-[var(--ql-text)]">
                  {report.suggestions.map((tip) => (
                    <li key={tip}>{tip}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          {/* Rolling WFO Windows Table */}
          <div className="overflow-x-auto rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface)] p-3">
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-[var(--ql-muted)]">
              Walk-Forward Windows (70% In-Sample / 30% Unseen Out-of-Sample)
            </h3>
            <table className="w-full text-left font-mono text-[11px]">
              <thead className="border-b border-[var(--ql-border)] text-[var(--ql-muted)]">
                <tr>
                  <th className="py-1.5">Window</th>
                  <th className="py-1.5">Selected Candidate</th>
                  <th className="py-1.5 text-right">IS / OOS Bars</th>
                  <th className="py-1.5 text-right">IS Return</th>
                  <th className="py-1.5 text-right">OOS Return</th>
                  <th className="py-1.5 text-right">OOS Trades</th>
                  <th className="py-1.5 text-right">OOS Sharpe</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--ql-border)]">
                {report.windows.map((win) => (
                  <tr key={win.window_index}>
                    <td className="py-1.5 font-semibold">W{win.window_index}</td>
                    <td className="py-1.5 text-[var(--ql-muted)]">{win.selected_candidate}</td>
                    <td className="py-1.5 text-right">
                      {win.is_bars} / {win.oos_bars}
                    </td>
                    <td className="py-1.5 text-right">{win.is_return_pct.toFixed(2)}%</td>
                    <td
                      className={`py-1.5 text-right font-semibold ${
                        win.oos_return_pct >= 0
                          ? 'text-[var(--ql-accent-text)]'
                          : 'text-[var(--ql-warn-text)]'
                      }`}
                    >
                      {win.oos_return_pct >= 0 ? '+' : ''}
                      {win.oos_return_pct.toFixed(2)}%
                    </td>
                    <td className="py-1.5 text-right">{win.oos_trades}</td>
                    <td className="py-1.5 text-right">{win.oos_sharpe.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <OptionsDsrPanel
            symbol={symbol}
            initialDsr={
              typeof report.oos_deflated_sharpe_ratio === 'number'
                ? {
                    observed_sharpe: report.oos_sharpe_ratio / Math.sqrt(252),
                    annualized_sharpe: report.oos_sharpe_ratio,
                    expected_max_sharpe_sr0: 0,
                    deflated_sharpe_ratio: report.oos_deflated_sharpe_ratio,
                    p_value: Math.max(0, 1 - report.oos_deflated_sharpe_ratio),
                    skewness: 0,
                    kurtosis: 3,
                    n_trials: report.dsr_trials_evaluated ?? 1,
                    sample_size: report.oos_trade_count,
                    passes_95_threshold: Boolean(report.oos_dsr_passes_95),
                  }
                : null
            }
          />

          {/* Mandatory Non-Predictive Disclaimer */}
          <p className="rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-3 py-2 text-center text-[11px] text-[var(--ql-muted)]">
            {report.disclaimer}
          </p>
        </div>
      )}
    </div>
  )
}
