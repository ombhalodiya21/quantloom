'use client'

import { useState } from 'react'
import { ArrowDown, ArrowUp, CheckCircle2, Code2, Plus, Sparkles, Trash2 } from 'lucide-react'
import { compileVisualBlocks } from '@/lib/api'
import type {
  MarketTimeframe,
  VisualCompileResponse,
  VisualConditionOperator,
  VisualConditionSpec,
  VisualIndicatorKind,
  VisualIndicatorSpec,
  VisualSizingMode,
  VisualStrategySpec,
} from '@/lib/types'
import { SlideOverDrawer } from '../ui/SlideOverDrawer'

interface VisualBuilderDrawerProps {
  open: boolean
  onClose: () => void
  symbol: string
  timeframe: MarketTimeframe
  onApplyCode: (code: string) => void
}

const INDICATOR_KINDS: VisualIndicatorKind[] = [
  'EMA',
  'SMA',
  'RSI',
  'ATR',
  'VWAP',
  'BB_UPPER',
  'BB_LOWER',
]

const OPERATORS: Array<{ value: VisualConditionOperator; label: string }> = [
  { value: 'cross_above', label: 'Crosses Above' },
  { value: 'cross_below', label: 'Crosses Below' },
  { value: 'gt', label: '>' },
  { value: 'gte', label: '>=' },
  { value: 'lt', label: '<' },
  { value: 'lte', label: '<=' },
]

const SIZING_MODES: Array<{ value: VisualSizingMode; label: string }> = [
  { value: 'fixed_pct', label: 'Fixed Equity %' },
  { value: 'risk_atr', label: 'ATR Risk Sizing' },
  { value: 'equal_weight', label: 'Equal Weight' },
  { value: 'fixed_units', label: 'Fixed Units' },
]

function makePresetSpec(
  preset: 'ema_cross' | 'rsi_reversion' | 'bb_breakout',
  symbol: string,
  timeframe: MarketTimeframe,
): VisualStrategySpec {
  const cleanSymbol = symbol.trim().toUpperCase() || 'BTCUSDT'
  if (preset === 'rsi_reversion') {
    return {
      name: 'RsiMeanReversion',
      universe: [cleanSymbol],
      timeframe,
      indicators: [
        { id: 'rsi_14', kind: 'RSI', period: 14, source: 'close', std_dev: '2.0' },
        { id: 'trend_sma', kind: 'SMA', period: 50, source: 'close', std_dev: '2.0' },
      ],
      entry_rules: {
        combinator: 'AND',
        conditions: [
          { left: 'rsi_14', operator: 'lt', right: '32' },
          { left: 'close', operator: 'gt', right: 'trend_sma' },
        ],
      },
      exit_rules: {
        stop_loss_pct: '2.5',
        take_profit_pct: '6.0',
        trailing_stop_pct: null,
        exit_on_opposite_signal: false,
        indicator_exit: {
          combinator: 'OR',
          conditions: [{ left: 'rsi_14', operator: 'gt', right: '68' }],
        },
      },
      position_sizing: {
        mode: 'fixed_pct',
        allocation_pct: '25',
        risk_pct_per_trade: '1',
        atr_period: 14,
        atr_multiplier: '2.0',
        fixed_units: '1',
      },
    }
  }
  if (preset === 'bb_breakout') {
    return {
      name: 'BollingerBreakout',
      universe: [cleanSymbol],
      timeframe,
      indicators: [
        { id: 'bb_up', kind: 'BB_UPPER', period: 20, source: 'close', std_dev: '2.0' },
        { id: 'bb_low', kind: 'BB_LOWER', period: 20, source: 'close', std_dev: '2.0' },
        { id: 'vwap_1', kind: 'VWAP', period: 20, source: 'close', std_dev: '2.0' },
      ],
      entry_rules: {
        combinator: 'AND',
        conditions: [
          { left: 'close', operator: 'cross_above', right: 'bb_up' },
          { left: 'close', operator: 'gt', right: 'vwap_1' },
        ],
      },
      exit_rules: {
        stop_loss_pct: '3.0',
        take_profit_pct: '9.0',
        trailing_stop_pct: '3.5',
        exit_on_opposite_signal: false,
        indicator_exit: {
          combinator: 'OR',
          conditions: [{ left: 'close', operator: 'lt', right: 'vwap_1' }],
        },
      },
      position_sizing: {
        mode: 'risk_atr',
        allocation_pct: '35',
        risk_pct_per_trade: '1.25',
        atr_period: 14,
        atr_multiplier: '2.0',
        fixed_units: '1',
      },
    }
  }
  return {
    name: 'DualEmaMomentum',
    universe: [cleanSymbol],
    timeframe,
    indicators: [
      { id: 'ema_fast', kind: 'EMA', period: 9, source: 'close', std_dev: '2.0' },
      { id: 'ema_slow', kind: 'EMA', period: 21, source: 'close', std_dev: '2.0' },
      { id: 'rsi_filter', kind: 'RSI', period: 14, source: 'close', std_dev: '2.0' },
    ],
    entry_rules: {
      combinator: 'AND',
      conditions: [
        { left: 'ema_fast', operator: 'cross_above', right: 'ema_slow' },
        { left: 'rsi_filter', operator: 'lt', right: '72' },
      ],
    },
    exit_rules: {
      stop_loss_pct: '2.5',
      take_profit_pct: '7.5',
      trailing_stop_pct: '3.0',
      exit_on_opposite_signal: true,
      indicator_exit: null,
    },
    position_sizing: {
      mode: 'risk_atr',
      allocation_pct: '30',
      risk_pct_per_trade: '1.0',
      atr_period: 14,
      atr_multiplier: '2.0',
      fixed_units: '1',
    },
  }
}

export function VisualBuilderDrawer({
  open,
  onClose,
  symbol,
  timeframe,
  onApplyCode,
}: VisualBuilderDrawerProps) {
  const [spec, setSpec] = useState<VisualStrategySpec>(() =>
    makePresetSpec('ema_cross', symbol, timeframe),
  )
  const [universeInput, setUniverseInput] = useState(
    () => (symbol.trim().toUpperCase() || 'BTCUSDT'),
  )
  const [compiled, setCompiled] = useState<VisualCompileResponse | null>(null)
  const [compiling, setCompiling] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const operandSuggestions = [
    ...spec.indicators.map((ind) => ind.id),
    'close',
    'open',
    'high',
    'low',
    'volume',
  ]

  const parseUniverse = (raw: string): string[] => {
    const items = raw
      .split(',')
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean)
    return items.length > 0 ? items : [symbol.trim().toUpperCase() || 'BTCUSDT']
  }

  const updateCondition = (
    idx: number,
    patch: Partial<VisualConditionSpec>,
  ) => {
    setSpec((prev) => ({
      ...prev,
      entry_rules: {
        ...prev.entry_rules,
        conditions: prev.entry_rules.conditions.map((cond, i) =>
          i === idx ? { ...cond, ...patch } : cond,
        ),
      },
    }))
    setCompiled(null)
  }

  const moveCondition = (idx: number, dir: -1 | 1) => {
    const target = idx + dir
    if (target < 0 || target >= spec.entry_rules.conditions.length) return
    setSpec((prev) => {
      const next = [...prev.entry_rules.conditions]
      const [item] = next.splice(idx, 1)
      next.splice(target, 0, item)
      return {
        ...prev,
        entry_rules: { ...prev.entry_rules, conditions: next },
      }
    })
    setCompiled(null)
  }

  const addIndicator = () => {
    const idx = spec.indicators.length + 1
    const candidateId = `ind_${idx}`
    const nextInd: VisualIndicatorSpec = {
      id: candidateId,
      kind: 'SMA',
      period: 20,
      source: 'close',
      std_dev: '2.0',
    }
    setSpec((prev) => ({ ...prev, indicators: [...prev.indicators, nextInd] }))
    setCompiled(null)
  }

  const handleCompile = async (syncToEditor: boolean) => {
    setCompiling(true)
    setError(null)
    try {
      const payload: VisualStrategySpec = {
        ...spec,
        universe: parseUniverse(universeInput),
      }
      const res = await compileVisualBlocks(payload)
      setCompiled(res)
      if (syncToEditor) {
        onApplyCode(res.code)
        onClose()
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to compile visual blocks')
    } finally {
      setCompiling(false)
    }
  }

  return (
    <SlideOverDrawer
      open={open}
      onClose={onClose}
      title="Visual Strategy Builder"
      subtitle="Deterministic block-to-Python compiler with zero LLM calls and strict AST sandbox validation."
      width="xl"
    >
      <div className="flex flex-col gap-5 text-xs">
        {/* Preset Bar */}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2">
          <div className="flex items-center gap-2">
            <span className="font-mono text-[11px] uppercase tracking-wider text-[var(--text-muted)]">
              Starter Templates
            </span>
            {(universeInput.trim().toUpperCase() !== (symbol.trim().toUpperCase() || 'BTCUSDT') ||
              spec.timeframe !== timeframe) && (
              <button
                type="button"
                onClick={() => {
                  const cleanSym = symbol.trim().toUpperCase() || 'BTCUSDT'
                  setUniverseInput(cleanSym)
                  setSpec((prev) => ({
                    ...prev,
                    universe: [cleanSym],
                    timeframe,
                  }))
                  setCompiled(null)
                }}
                className="rounded border border-[color-mix(in_srgb,var(--accent-cyan)_45%,transparent)] bg-[color-mix(in_srgb,var(--accent-cyan)_12%,transparent)] px-2 py-0.5 font-mono text-[10px] text-[var(--accent-cyan)] transition hover:brightness-110"
              >
                Use {symbol.trim().toUpperCase() || 'BTCUSDT'} · {timeframe}
              </button>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                { id: 'ema_cross', label: 'Dual EMA + RSI' },
                { id: 'rsi_reversion', label: 'RSI Mean Reversion' },
                { id: 'bb_breakout', label: 'Bollinger Breakout' },
              ] as const
            ).map((preset) => (
              <button
                key={preset.id}
                type="button"
                onClick={() => {
                  const next = makePresetSpec(preset.id, symbol, timeframe)
                  setSpec(next)
                  setUniverseInput(next.universe.join(', '))
                  setCompiled(null)
                  setError(null)
                }}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 font-mono text-[11px] text-[var(--text-primary)] transition hover:border-[var(--accent-blue)]"
              >
                {preset.label}
              </button>
            ))}
          </div>
        </div>

        {/* Strategy Metadata */}
        <section className="grid gap-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 sm:grid-cols-3">
          <label className="flex flex-col gap-1">
            <span className="font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
              Strategy Class Name
            </span>
            <input
              type="text"
              value={spec.name}
              onChange={(e) => {
                setSpec((prev) => ({ ...prev, name: e.target.value }))
                setCompiled(null)
              }}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
              Universe (comma-separated)
            </span>
            <input
              type="text"
              value={universeInput}
              onChange={(e) => {
                setUniverseInput(e.target.value)
                setCompiled(null)
              }}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
              Bar Timeframe
            </span>
            <select
              value={spec.timeframe}
              onChange={(e) => {
                setSpec((prev) => ({
                  ...prev,
                  timeframe: e.target.value as MarketTimeframe | '4h',
                }))
                setCompiled(null)
              }}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
            >
              {(['1m', '5m', '15m', '1h', '4h', '1d'] as const).map((tf) => (
                <option key={tf} value={tf}>
                  {tf}
                </option>
              ))}
            </select>
          </label>
        </section>

        {/* Indicators */}
        <section className="flex flex-col gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
          <div className="flex items-center justify-between">
            <h3 className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
              1. Indicator Blocks ({spec.indicators.length})
            </h3>
            <button
              type="button"
              onClick={addIndicator}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 font-mono text-[11px] text-[var(--text-primary)] hover:border-[var(--accent-blue)]"
            >
              <Plus className="h-3 w-3" /> Add Indicator
            </button>
          </div>
          <div className="flex flex-col gap-2">
            {spec.indicators.map((ind, idx) => (
              <div
                key={`${ind.id}-${idx}`}
                className="grid items-center gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2 sm:grid-cols-[1.1fr_0.9fr_0.7fr_0.8fr_auto]"
              >
                <input
                  aria-label="Indicator id"
                  type="text"
                  value={ind.id}
                  onChange={(e) => {
                    const nextId = e.target.value
                    setSpec((prev) => ({
                      ...prev,
                      indicators: prev.indicators.map((item, i) =>
                        i === idx ? { ...item, id: nextId } : item,
                      ),
                    }))
                    setCompiled(null)
                  }}
                  placeholder="ema_fast"
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 font-mono text-xs text-[var(--text-primary)]"
                />
                <select
                  aria-label="Indicator kind"
                  value={ind.kind}
                  onChange={(e) => {
                    const kind = e.target.value as VisualIndicatorKind
                    setSpec((prev) => ({
                      ...prev,
                      indicators: prev.indicators.map((item, i) =>
                        i === idx ? { ...item, kind } : item,
                      ),
                    }))
                    setCompiled(null)
                  }}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 font-mono text-xs text-[var(--text-primary)]"
                >
                  {INDICATOR_KINDS.map((k) => (
                    <option key={k} value={k}>
                      {k}
                    </option>
                  ))}
                </select>
                <input
                  aria-label="Indicator period"
                  type="number"
                  min={1}
                  max={500}
                  value={ind.period}
                  onChange={(e) => {
                    const period = Math.max(1, Number(e.target.value) || 14)
                    setSpec((prev) => ({
                      ...prev,
                      indicators: prev.indicators.map((item, i) =>
                        i === idx ? { ...item, period } : item,
                      ),
                    }))
                    setCompiled(null)
                  }}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 font-mono text-xs tabular-nums text-[var(--text-primary)]"
                />
                <select
                  aria-label="Indicator source"
                  value={ind.source}
                  onChange={(e) => {
                    const source = e.target.value as 'close' | 'open' | 'high' | 'low'
                    setSpec((prev) => ({
                      ...prev,
                      indicators: prev.indicators.map((item, i) =>
                        i === idx ? { ...item, source } : item,
                      ),
                    }))
                    setCompiled(null)
                  }}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 font-mono text-xs text-[var(--text-primary)]"
                >
                  <option value="close">close</option>
                  <option value="open">open</option>
                  <option value="high">high</option>
                  <option value="low">low</option>
                </select>
                <button
                  type="button"
                  onClick={() => {
                    setSpec((prev) => ({
                      ...prev,
                      indicators: prev.indicators.filter((_, i) => i !== idx),
                    }))
                    setCompiled(null)
                  }}
                  aria-label="Remove indicator"
                  className="rounded border border-[var(--border-subtle)] p-1 text-[var(--text-muted)] hover:border-[var(--accent-crimson)] hover:text-[var(--accent-crimson)]"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        </section>

        {/* Entry Rules */}
        <section className="flex flex-col gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <h3 className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                2. Entry Rules
              </h3>
              <select
                aria-label="Entry combinator"
                value={spec.entry_rules.combinator}
                onChange={(e) => {
                  setSpec((prev) => ({
                    ...prev,
                    entry_rules: {
                      ...prev.entry_rules,
                      combinator: e.target.value as 'AND' | 'OR',
                    },
                  }))
                  setCompiled(null)
                }}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-0.5 font-mono text-[11px] text-[var(--text-primary)]"
              >
                <option value="AND">ALL match (AND)</option>
                <option value="OR">ANY match (OR)</option>
              </select>
            </div>
            <button
              type="button"
              onClick={() => {
                const defaultLeft = spec.indicators[0]?.id ?? 'close'
                setSpec((prev) => ({
                  ...prev,
                  entry_rules: {
                    ...prev.entry_rules,
                    conditions: [
                      ...prev.entry_rules.conditions,
                      { left: defaultLeft, operator: 'gt', right: 'close' },
                    ],
                  },
                }))
                setCompiled(null)
              }}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 font-mono text-[11px] text-[var(--text-primary)] hover:border-[var(--accent-blue)]"
            >
              <Plus className="h-3 w-3" /> Add Condition
            </button>
          </div>

          <datalist id="visual-builder-operands">
            {operandSuggestions.map((item) => (
              <option key={item} value={item} />
            ))}
          </datalist>

          <div className="flex flex-col gap-2">
            {spec.entry_rules.conditions.map((cond, idx) => (
              <div
                key={`cond-${idx}`}
                className="grid items-center gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2 sm:grid-cols-[1fr_1fr_1fr_auto]"
              >
                <input
                  list="visual-builder-operands"
                  aria-label="Condition left operand"
                  value={cond.left}
                  onChange={(e) => updateCondition(idx, { left: e.target.value })}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 font-mono text-xs text-[var(--text-primary)]"
                />
                <select
                  aria-label="Condition operator"
                  value={cond.operator}
                  onChange={(e) =>
                    updateCondition(idx, {
                      operator: e.target.value as VisualConditionOperator,
                    })
                  }
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 font-mono text-xs text-[var(--text-primary)]"
                >
                  {OPERATORS.map((op) => (
                    <option key={op.value} value={op.value}>
                      {op.label}
                    </option>
                  ))}
                </select>
                <input
                  list="visual-builder-operands"
                  aria-label="Condition right operand"
                  value={cond.right}
                  onChange={(e) => updateCondition(idx, { right: e.target.value })}
                  placeholder="operand or number (e.g. 70)"
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 font-mono text-xs text-[var(--text-primary)]"
                />
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    disabled={idx === 0}
                    onClick={() => moveCondition(idx, -1)}
                    aria-label="Move condition up"
                    className="rounded border border-[var(--border-subtle)] p-1 text-[var(--text-muted)] disabled:opacity-35"
                  >
                    <ArrowUp className="h-3 w-3" />
                  </button>
                  <button
                    type="button"
                    disabled={idx === spec.entry_rules.conditions.length - 1}
                    onClick={() => moveCondition(idx, 1)}
                    aria-label="Move condition down"
                    className="rounded border border-[var(--border-subtle)] p-1 text-[var(--text-muted)] disabled:opacity-35"
                  >
                    <ArrowDown className="h-3 w-3" />
                  </button>
                  <button
                    type="button"
                    disabled={spec.entry_rules.conditions.length <= 1}
                    onClick={() => {
                      setSpec((prev) => ({
                        ...prev,
                        entry_rules: {
                          ...prev.entry_rules,
                          conditions: prev.entry_rules.conditions.filter((_, i) => i !== idx),
                        },
                      }))
                      setCompiled(null)
                    }}
                    aria-label="Remove condition"
                    className="rounded border border-[var(--border-subtle)] p-1 text-[var(--text-muted)] hover:text-[var(--accent-crimson)] disabled:opacity-35"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Exit & Position Sizing */}
        <section className="grid gap-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 sm:grid-cols-2">
          <div className="flex flex-col gap-2">
            <h3 className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
              3. Exits &amp; Brackets
            </h3>
            <div className="grid grid-cols-3 gap-2">
              <label className="flex flex-col gap-1">
                <span className="font-mono text-[10px] text-[var(--text-muted)]">Stop Loss %</span>
                <input
                  type="text"
                  value={spec.exit_rules.stop_loss_pct ?? ''}
                  onChange={(e) => {
                    setSpec((prev) => ({
                      ...prev,
                      exit_rules: {
                        ...prev.exit_rules,
                        stop_loss_pct: e.target.value.trim() || null,
                      },
                    }))
                    setCompiled(null)
                  }}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 font-mono text-xs tabular-nums text-[var(--text-primary)]"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="font-mono text-[10px] text-[var(--text-muted)]">Take Profit %</span>
                <input
                  type="text"
                  value={spec.exit_rules.take_profit_pct ?? ''}
                  onChange={(e) => {
                    setSpec((prev) => ({
                      ...prev,
                      exit_rules: {
                        ...prev.exit_rules,
                        take_profit_pct: e.target.value.trim() || null,
                      },
                    }))
                    setCompiled(null)
                  }}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 font-mono text-xs tabular-nums text-[var(--text-primary)]"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="font-mono text-[10px] text-[var(--text-muted)]">Trail %</span>
                <input
                  type="text"
                  value={spec.exit_rules.trailing_stop_pct ?? ''}
                  onChange={(e) => {
                    setSpec((prev) => ({
                      ...prev,
                      exit_rules: {
                        ...prev.exit_rules,
                        trailing_stop_pct: e.target.value.trim() || null,
                      },
                    }))
                    setCompiled(null)
                  }}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 font-mono text-xs tabular-nums text-[var(--text-primary)]"
                />
              </label>
            </div>
            <label className="mt-1 inline-flex items-center gap-2 font-mono text-[11px] text-[var(--text-primary)]">
              <input
                type="checkbox"
                checked={spec.exit_rules.exit_on_opposite_signal}
                onChange={(e) => {
                  setSpec((prev) => ({
                    ...prev,
                    exit_rules: {
                      ...prev.exit_rules,
                      exit_on_opposite_signal: e.target.checked,
                    },
                  }))
                  setCompiled(null)
                }}
              />
              Exit on opposite signal reversal
            </label>
          </div>

          <div className="flex flex-col gap-2">
            <h3 className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
              4. Position Sizing
            </h3>
            <select
              aria-label="Position sizing mode"
              value={spec.position_sizing.mode}
              onChange={(e) => {
                setSpec((prev) => ({
                  ...prev,
                  position_sizing: {
                    ...prev.position_sizing,
                    mode: e.target.value as VisualSizingMode,
                  },
                }))
                setCompiled(null)
              }}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 font-mono text-xs text-[var(--text-primary)]"
            >
              {SIZING_MODES.map((m) => (
                <option key={m.value} value={m.value}>
                  {m.label}
                </option>
              ))}
            </select>
            <div className="grid grid-cols-2 gap-2">
              <label className="flex flex-col gap-1">
                <span className="font-mono text-[10px] text-[var(--text-muted)]">
                  Allocation Cap %
                </span>
                <input
                  type="text"
                  value={spec.position_sizing.allocation_pct}
                  onChange={(e) => {
                    setSpec((prev) => ({
                      ...prev,
                      position_sizing: {
                        ...prev.position_sizing,
                        allocation_pct: e.target.value,
                      },
                    }))
                    setCompiled(null)
                  }}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 font-mono text-xs tabular-nums text-[var(--text-primary)]"
                />
              </label>
              {spec.position_sizing.mode === 'risk_atr' ? (
                <label className="flex flex-col gap-1">
                  <span className="font-mono text-[10px] text-[var(--text-muted)]">
                    Risk / Trade %
                  </span>
                  <input
                    type="text"
                    value={spec.position_sizing.risk_pct_per_trade}
                    onChange={(e) => {
                      setSpec((prev) => ({
                        ...prev,
                        position_sizing: {
                          ...prev.position_sizing,
                          risk_pct_per_trade: e.target.value,
                        },
                      }))
                      setCompiled(null)
                    }}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 font-mono text-xs tabular-nums text-[var(--text-primary)]"
                  />
                </label>
              ) : (
                <label className="flex flex-col gap-1">
                  <span className="font-mono text-[10px] text-[var(--text-muted)]">
                    Fixed Units
                  </span>
                  <input
                    type="text"
                    value={spec.position_sizing.fixed_units}
                    onChange={(e) => {
                      setSpec((prev) => ({
                        ...prev,
                        position_sizing: {
                          ...prev.position_sizing,
                          fixed_units: e.target.value,
                        },
                      }))
                      setCompiled(null)
                    }}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 font-mono text-xs tabular-nums text-[var(--text-primary)]"
                  />
                </label>
              )}
            </div>
          </div>
        </section>

        {error && (
          <div className="rounded border border-[color-mix(in_srgb,var(--accent-crimson)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-crimson)_12%,transparent)] px-3 py-2 font-mono text-[11px] text-[var(--accent-crimson)]">
            {error}
          </div>
        )}

        {/* Action Row */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-subtle)] pt-3">
          <button
            type="button"
            disabled={compiling}
            onClick={() => void handleCompile(false)}
            className="inline-flex items-center gap-1.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-mono text-xs font-medium text-[var(--text-primary)] transition hover:border-[var(--accent-blue)] disabled:opacity-50"
          >
            <Code2 className="h-3.5 w-3.5" />
            {compiling ? 'Compiling...' : 'Preview Python'}
          </button>
          <button
            type="button"
            disabled={compiling}
            onClick={() => {
              if (compiled?.ast_valid && compiled.code) {
                onApplyCode(compiled.code)
                onClose()
              } else {
                void handleCompile(true)
              }
            }}
            className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-blue)] px-3.5 py-1.5 font-mono text-xs font-semibold text-[var(--text-on-accent)] transition hover:brightness-110 disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5" />
            Compile &amp; Sync to Editor
          </button>
        </div>

        {/* Deterministic Python Preview */}
        {compiled && (
          <section className="flex flex-col gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-mono text-[11px]">
                <CheckCircle2 className="h-3.5 w-3.5 text-[var(--accent-emerald)]" />
                <span className="font-semibold text-[var(--text-primary)]">
                  {compiled.class_name}
                </span>
                <span className="rounded border border-[color-mix(in_srgb,var(--accent-emerald)_40%,transparent)] bg-[color-mix(in_srgb,var(--accent-emerald)_12%,transparent)] px-1.5 py-0.5 text-[10px] text-[var(--accent-emerald)]">
                  AST CLEAN · Warmup {compiled.warmup_bars} bars
                </span>
              </div>
              <span className="font-mono text-[10px] text-[var(--text-muted)]">
                {compiled.summary}
              </span>
            </div>
            <pre className="max-h-72 overflow-auto rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 font-mono text-[11px] leading-relaxed text-[var(--text-primary)]">
              {compiled.code}
            </pre>
          </section>
        )}
      </div>
    </SlideOverDrawer>
  )
}
