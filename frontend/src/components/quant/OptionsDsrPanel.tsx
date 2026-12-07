'use client'

import { useEffect, useMemo, useState } from 'react'
import { Activity, Calculator, ShieldAlert, ShieldCheck } from 'lucide-react'
import {
  calculateDsr,
  calculateOptionsGreeks,
  calculateOptionsIv,
} from '@/lib/api'
import type {
  BlackScholesResult,
  CurvePoint,
  DsrResult,
  ImpliedVolatilityResult,
} from '@/lib/types'

interface OptionsDsrPanelProps {
  symbol?: string
  initialDsr?: DsrResult | null
  equityCurve?: CurvePoint[]
  defaultOpen?: boolean
}

export function OptionsDsrPanel({
  symbol = 'BTCUSDT',
  initialDsr = null,
  equityCurve = [],
  defaultOpen = false,
}: OptionsDsrPanelProps) {
  const [open, setOpen] = useState(defaultOpen)
  const [activeTab, setActiveTab] = useState<'dsr' | 'options'>('dsr')

  // DSR state
  const [trials, setTrials] = useState<string>(String(initialDsr?.n_trials ?? 1))
  const [dsr, setDsr] = useState<DsrResult | null>(initialDsr)
  const [dsrBusy, setDsrBusy] = useState(false)
  const [dsrError, setDsrError] = useState<string | null>(null)

  // Black-Scholes state
  const [optionType, setOptionType] = useState<'call' | 'put'>('call')
  const [spot, setSpot] = useState('100')
  const [strike, setStrike] = useState('105')
  const [ratePct, setRatePct] = useState('5')
  const [divPct, setDivPct] = useState('0')
  const [volPct, setVolPct] = useState('25')
  const [days, setDays] = useState('30')
  const [greeks, setGreeks] = useState<BlackScholesResult | null>(null)
  const [greeksError, setGreeksError] = useState<string | null>(null)

  // Implied Vol solver state
  const [marketPrice, setMarketPrice] = useState('3.20')
  const [ivResult, setIvResult] = useState<ImpliedVolatilityResult | null>(null)
  const [ivError, setIvError] = useState<string | null>(null)

  useEffect(() => {
    setDsr(initialDsr)
    if (initialDsr?.n_trials) setTrials(String(initialDsr.n_trials))
  }, [initialDsr])

  const barReturns = useMemo(() => {
    if (equityCurve.length < 2) {
      return [0.004, -0.001, 0.006, 0.003, -0.002, 0.005, 0.002, 0.004, -0.001, 0.003]
    }
    const rets: number[] = []
    for (let i = 1; i < equityCurve.length; i += 1) {
      const prev = equityCurve[i - 1]?.value ?? 0
      const cur = equityCurve[i]?.value ?? 0
      if (prev > 0) rets.push((cur - prev) / prev)
    }
    return rets.length >= 2 ? rets : [0.004, -0.001, 0.006, 0.003]
  }, [equityCurve])

  const runDsrCalculation = async () => {
    setDsrError(null)
    setDsrBusy(true)
    try {
      const res = await calculateDsr({
        returns: barReturns,
        n_trials: Math.max(1, Number(trials) || 1),
        periods_per_year: 252,
      })
      setDsr(res)
    } catch (err) {
      setDsrError(err instanceof Error ? err.message : 'DSR calculation failed.')
    } finally {
      setDsrBusy(false)
    }
  }

  const runGreeksCalculation = async () => {
    setGreeksError(null)
    try {
      const res = await calculateOptionsGreeks({
        option_type: optionType,
        spot: Number(spot) || 100,
        strike: Number(strike) || 105,
        rate: (Number(ratePct) || 0) / 100,
        dividend_yield: (Number(divPct) || 0) / 100,
        volatility: (Number(volPct) || 20) / 100,
        days_to_expiry: Math.max(0, Number(days) || 30),
      })
      setGreeks(res)
      setMarketPrice(res.price.toFixed(2))
    } catch (err) {
      setGreeksError(err instanceof Error ? err.message : 'Options calculation failed.')
    }
  }

  const runIvSolve = async () => {
    setIvError(null)
    try {
      const res = await calculateOptionsIv({
        option_type: optionType,
        market_price: Number(marketPrice) || 0,
        spot: Number(spot) || 100,
        strike: Number(strike) || 105,
        rate: (Number(ratePct) || 0) / 100,
        dividend_yield: (Number(divPct) || 0) / 100,
        days_to_expiry: Math.max(0, Number(days) || 30),
      })
      setIvResult(res)
    } catch (err) {
      setIvError(err instanceof Error ? err.message : 'Implied volatility solve failed.')
    }
  }

  // Deterministic payoff curve across [0.75 * K, 1.25 * K]
  const payoffPoints = useMemo(() => {
    const kNum = Math.max(1, Number(strike) || 105)
    const prem = greeks?.price ?? (Number(marketPrice) || 0)
    const pts: Array<{ s: number; payoff: number }> = []
    for (let i = 0; i <= 20; i += 1) {
      const sVal = kNum * (0.75 + (0.5 * i) / 20)
      const intrinsic = optionType === 'call' ? Math.max(sVal - kNum, 0) : Math.max(kNum - sVal, 0)
      pts.push({ s: sVal, payoff: intrinsic - prem })
    }
    return pts
  }, [strike, optionType, greeks?.price, marketPrice])

  const payoffPath = useMemo(() => {
    if (!payoffPoints.length) return ''
    const minP = Math.min(...payoffPoints.map((p) => p.payoff), -1)
    const maxP = Math.max(...payoffPoints.map((p) => p.payoff), 1)
    const span = Math.max(maxP - minP, 1e-6)
    return payoffPoints
      .map((p, idx) => {
        const x = (idx / (payoffPoints.length - 1)) * 260
        const y = 70 - ((p.payoff - minP) / span) * 60
        return `${idx === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`
      })
      .join(' ')
  }, [payoffPoints])

  const dsrProbPct = dsr ? dsr.deflated_sharpe_ratio * 100 : null

  return (
    <div className="rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface)]">
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
        <button
          type="button"
          onClick={() => setOpen((prev) => !prev)}
          className="inline-flex items-center gap-2 font-mono text-xs font-semibold text-[var(--ql-text)]"
        >
          <Calculator className="h-3.5 w-3.5 text-[var(--accent-cyan)]" />
          <span>Options &amp; DSR Analytics ({symbol})</span>
          <span className="text-[10px] font-normal text-[var(--ql-muted)]">
            {open ? 'Hide' : 'Expand'}
          </span>
        </button>
        {dsrProbPct !== null && (
          <span
            className={`inline-flex items-center gap-1 rounded px-2 py-0.5 font-mono text-[10px] font-semibold tabular-nums ${
              dsr?.passes_95_threshold
                ? 'bg-[color-mix(in_srgb,var(--accent-cyan)_15%,transparent)] text-[var(--accent-cyan)]'
                : 'bg-[color-mix(in_srgb,var(--accent-amber)_15%,transparent)] text-[var(--accent-amber)]'
            }`}
          >
            {dsr?.passes_95_threshold ? (
              <ShieldCheck className="h-3 w-3" />
            ) : (
              <ShieldAlert className="h-3 w-3" />
            )}
            <span>DSR {dsrProbPct.toFixed(1)}%</span>
          </span>
        )}
      </div>

      {open && (
        <div className="space-y-3 border-t border-[var(--ql-border)] p-3 text-xs">
          <div className="inline-flex gap-1 rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] p-0.5 font-mono text-[11px]">
            <button
              type="button"
              onClick={() => setActiveTab('dsr')}
              className={`rounded px-2.5 py-1 ${
                activeTab === 'dsr'
                  ? 'bg-[var(--accent-blue)] text-white'
                  : 'text-[var(--ql-muted)] hover:text-[var(--ql-text)]'
              }`}
            >
              Deflated Sharpe (DSR)
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('options')}
              className={`rounded px-2.5 py-1 ${
                activeTab === 'options'
                  ? 'bg-[var(--accent-blue)] text-white'
                  : 'text-[var(--ql-muted)] hover:text-[var(--ql-text)]'
              }`}
            >
              Black-Scholes Greeks &amp; IV
            </button>
          </div>

          {activeTab === 'dsr' && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-end gap-3">
                <label className="text-[11px] text-[var(--ql-muted)]">
                  Trials Evaluated (N)
                  <input
                    type="number"
                    min={1}
                    max={100000}
                    value={trials}
                    onChange={(e) => setTrials(e.target.value)}
                    className="mt-1 block w-28 rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1 font-mono text-xs tabular-nums text-[var(--ql-text)]"
                  />
                </label>
                <button
                  type="button"
                  disabled={dsrBusy}
                  onClick={runDsrCalculation}
                  className="rounded bg-[var(--accent-blue)] px-3 py-1.5 font-mono text-[11px] font-semibold text-white hover:brightness-110 disabled:opacity-60"
                >
                  {dsrBusy ? 'Computing...' : 'Compute DSR'}
                </button>
              </div>
              {dsrError && <p className="text-[11px] text-[var(--accent-amber)]">{dsrError}</p>}
              {dsr && (
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
                  {[
                    { label: 'DSR Probability', val: `${(dsr.deflated_sharpe_ratio * 100).toFixed(2)}%` },
                    { label: 'Expected Max SR₀', val: dsr.expected_max_sharpe_sr0.toFixed(4) },
                    { label: 'Observed Ann. SR', val: dsr.annualized_sharpe.toFixed(2) },
                    { label: 'Skew / Kurtosis', val: `${dsr.skewness.toFixed(2)} / ${dsr.kurtosis.toFixed(2)}` },
                    { label: 'Sample Bars (T)', val: String(dsr.sample_size) },
                  ].map((item) => (
                    <div
                      key={item.label}
                      className="rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] p-2"
                    >
                      <div className="text-[10px] uppercase text-[var(--ql-muted)]">{item.label}</div>
                      <div className="mt-0.5 font-mono text-xs font-semibold tabular-nums text-[var(--ql-text)]">
                        {item.val}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {activeTab === 'options' && (
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-7">
                <label className="text-[10px] text-[var(--ql-muted)]">
                  Side
                  <select
                    value={optionType}
                    onChange={(e) => setOptionType(e.target.value as 'call' | 'put')}
                    className="mt-1 w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1 font-mono text-xs text-[var(--ql-text)]"
                  >
                    <option value="call">CALL</option>
                    <option value="put">PUT</option>
                  </select>
                </label>
                {[
                  { label: 'Spot (S)', val: spot, set: setSpot },
                  { label: 'Strike (K)', val: strike, set: setStrike },
                  { label: 'Rate (%)', val: ratePct, set: setRatePct },
                  { label: 'Div (%)', val: divPct, set: setDivPct },
                  { label: 'IV (%)', val: volPct, set: setVolPct },
                  { label: 'DTE (d)', val: days, set: setDays },
                ].map((f) => (
                  <label key={f.label} className="text-[10px] text-[var(--ql-muted)]">
                    {f.label}
                    <input
                      value={f.val}
                      onChange={(e) => f.set(e.target.value)}
                      className="mt-1 w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1 font-mono text-xs tabular-nums text-[var(--ql-text)]"
                    />
                  </label>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={runGreeksCalculation}
                  className="inline-flex items-center gap-1 rounded bg-[var(--accent-blue)] px-3 py-1.5 font-mono text-[11px] font-semibold text-white hover:brightness-110"
                >
                  <Activity className="h-3.5 w-3.5" />
                  <span>Calculate Greeks</span>
                </button>
                <div className="inline-flex items-center gap-1.5">
                  <input
                    value={marketPrice}
                    onChange={(e) => setMarketPrice(e.target.value)}
                    aria-label="Option market price"
                    className="w-20 rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1 font-mono text-xs tabular-nums text-[var(--ql-text)]"
                  />
                  <button
                    type="button"
                    onClick={runIvSolve}
                    className="rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1 font-mono text-[11px] text-[var(--ql-text)] hover:border-[var(--accent-cyan)]"
                  >
                    Solve IV
                  </button>
                </div>
                {ivResult && (
                  <span className="font-mono text-[11px] tabular-nums text-[var(--accent-cyan)]">
                    IV: {(ivResult.implied_volatility * 100).toFixed(2)}%
                  </span>
                )}
              </div>
              {greeksError && <p className="text-[11px] text-[var(--accent-amber)]">{greeksError}</p>}
              {ivError && <p className="text-[11px] text-[var(--accent-amber)]">{ivError}</p>}

              <div className="grid gap-3 lg:grid-cols-[1.5fr_1fr]">
                <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
                  {[
                    { label: 'Price', val: greeks ? greeks.price.toFixed(4) : '—' },
                    { label: 'Delta Δ', val: greeks ? greeks.delta.toFixed(4) : '—' },
                    { label: 'Gamma Γ', val: greeks ? greeks.gamma.toFixed(5) : '—' },
                    { label: 'Vega ν', val: greeks ? greeks.vega.toFixed(4) : '—' },
                    { label: 'Theta Θ/d', val: greeks ? greeks.theta.toFixed(4) : '—' },
                    { label: 'Rho ρ', val: greeks ? greeks.rho.toFixed(4) : '—' },
                  ].map((g) => (
                    <div
                      key={g.label}
                      className="rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] p-2"
                    >
                      <div className="text-[10px] text-[var(--ql-muted)]">{g.label}</div>
                      <div className="mt-0.5 font-mono text-xs font-semibold tabular-nums text-[var(--ql-text)]">
                        {g.val}
                      </div>
                    </div>
                  ))}
                </div>
                <div className="rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] p-2">
                  <div className="mb-1 text-[10px] font-mono uppercase text-[var(--ql-muted)]">
                    Expiry Payoff Profile
                  </div>
                  <svg viewBox="0 0 260 80" className="h-16 w-full">
                    <line x1="0" y1="45" x2="260" y2="45" stroke="currentColor" strokeOpacity="0.2" strokeDasharray="3 3" />
                    <path d={payoffPath} fill="none" stroke="var(--accent-cyan)" strokeWidth="2" />
                  </svg>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
