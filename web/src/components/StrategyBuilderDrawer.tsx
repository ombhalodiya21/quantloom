/**
 * Strategy Builder drawer.
 *
 * Docked side panel that complements the option chain with:
 * - one-click strategy presets snapped to live strikes/LTPs/IVs,
 * - an editable multi-leg ticket (enable, flip, lots, strike, price, expiry),
 * - What-If controls (target spot %, IV shift, days forward),
 * - payoff simulation KPIs, Greeks, 2026 margin & STT/charges previews.
 *
 * Simulation calls are debounced against `POST /api/fno/payoff/simulate`; the
 * component renders purely from the typed API response and never mutates it.
 */

import { RotateCcw, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  fetchPayoffPresets,
  simulatePayoff,
} from "../services/apiClient";
import type {
  MarginEstimate,
  CostPreview,
  OptionChainRow,
  PayoffSimulationRequest,
  PayoffSimulationResult,
  StrategyAction,
  StrategyLeg,
  StrategyPresetMeta,
} from "../types/workspace";
import { PayoffChart } from "./PayoffChart";

export interface StrategyBuilderDrawerProps {
  open: boolean;
  onClose: () => void;
  underlying: string;
  spot: number;
  expiry: string;
  availableExpiries: string[];
  lotSize: number;
  rows: OptionChainRow[];
  legs: StrategyLeg[];
  onLegsChange: (legs: StrategyLeg[]) => void;
  callWall?: number | null;
  putWall?: number | null;
}

const FALLBACK_PRESETS: StrategyPresetMeta[] = [
  {
    id: "iron_condor",
    name: "Iron Condor",
    bias: "Neutral / Range-bound",
    risk_profile: "Defined risk, capped reward",
    description: "Sell OTM CE/PE and buy further OTM wings to cap tail risk.",
  },
  {
    id: "short_strangle",
    name: "Short Strangle",
    bias: "Neutral / Low volatility",
    risk_profile: "Undefined risk, premium collection",
    description: "Sell OTM call and put to collect theta in a wide range.",
  },
  {
    id: "iron_fly",
    name: "Iron Fly",
    bias: "Neutral / Pin risk",
    risk_profile: "Defined risk, high theta",
    description: "Sell ATM CE/PE and buy OTM wings for defined-risk theta.",
  },
  {
    id: "bull_call_spread",
    name: "Bull Call Spread",
    bias: "Bullish",
    risk_profile: "Defined risk, limited reward",
    description: "Buy ATM call and sell an OTM call to finance the debit.",
  },
  {
    id: "bear_put_spread",
    name: "Bear Put Spread",
    bias: "Bearish",
    risk_profile: "Defined risk, limited reward",
    description: "Buy ATM put and sell an OTM put to finance the debit.",
  },
  {
    id: "call_calendar_spread",
    name: "Call Calendar Spread",
    bias: "Neutral / Term-structure",
    risk_profile: "Defined risk, multi-expiry",
    description: "Sell near-expiry ATM call and buy far-expiry ATM call.",
  },
];

type LegSpec = {
  action: StrategyAction;
  side: "CE" | "PE";
  offset: number;
  useFarExpiry?: boolean;
};

const PRESET_SPECS: Record<string, LegSpec[]> = {
  iron_condor: [
    { action: "SELL", side: "CE", offset: 2 },
    { action: "BUY", side: "CE", offset: 4 },
    { action: "SELL", side: "PE", offset: -2 },
    { action: "BUY", side: "PE", offset: -4 },
  ],
  short_strangle: [
    { action: "SELL", side: "CE", offset: 2 },
    { action: "SELL", side: "PE", offset: -2 },
  ],
  iron_fly: [
    { action: "SELL", side: "CE", offset: 0 },
    { action: "SELL", side: "PE", offset: 0 },
    { action: "BUY", side: "CE", offset: 3 },
    { action: "BUY", side: "PE", offset: -3 },
  ],
  bull_call_spread: [
    { action: "BUY", side: "CE", offset: 0 },
    { action: "SELL", side: "CE", offset: 2 },
  ],
  bear_put_spread: [
    { action: "BUY", side: "PE", offset: 0 },
    { action: "SELL", side: "PE", offset: -2 },
  ],
  call_calendar_spread: [
    { action: "SELL", side: "CE", offset: 0 },
    { action: "BUY", side: "CE", offset: 0, useFarExpiry: true },
  ],
};

function clampIndex(index: number, count: number): number {
  return Math.min(Math.max(index, 0), count - 1);
}

function buildLocalPresetLegs(
  presetId: string,
  spot: number,
  rows: OptionChainRow[],
  nearExpiry: string,
  farExpiry: string | null,
  lotSize: number,
  idPrefix: string,
): { legs: StrategyLeg[] | null; error: string | null } {
  const specs = PRESET_SPECS[presetId];
  if (!specs) return { legs: null, error: `Unknown preset: ${presetId}.` };
  const sorted = [...rows].sort((a, b) => a.strike - b.strike);
  if (sorted.length === 0) {
    return { legs: null, error: "Load an option chain before applying a preset." };
  }
  if (specs.some((spec) => spec.useFarExpiry) && !farExpiry) {
    return {
      legs: null,
      error: "A further expiry is required for the call calendar spread.",
    };
  }
  let atmIndex = 0;
  let bestDistance = Number.POSITIVE_INFINITY;
  sorted.forEach((row, index) => {
    const distance = Math.abs(row.strike - spot);
    if (distance < bestDistance) {
      bestDistance = distance;
      atmIndex = index;
    }
  });

  const legs: StrategyLeg[] = specs.map((spec, index) => {
    const row = sorted[clampIndex(atmIndex + spec.offset, sorted.length)];
    const legView = spec.side === "CE" ? row.ce : row.pe;
    return {
      leg_id: `${idPrefix}-${presetId}-${index + 1}`,
      instrument_type: spec.side,
      action: spec.action,
      strike: row.strike,
      expiry: spec.useFarExpiry ? (farExpiry as string) : nearExpiry,
      lots: 1,
      lot_size: lotSize > 0 ? lotSize : null,
      entry_price: Math.max(legView?.ltp ?? 0, 0),
      iv: legView?.iv ?? null,
      enabled: true,
    };
  });
  return { legs, error: null };
}

function formatMoney(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const sign = value < 0 ? "−" : "";
  return `${sign}₹${Math.abs(value).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function formatSignedMoney(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  if (value > 0) return `+₹${value.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
  if (value < 0) {
    return `−₹${Math.abs(value).toLocaleString(undefined, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })}`;
  }
  return "₹0.00";
}

function formatPlainNumber(value: number, digits = 2): string {
  if (!Number.isFinite(value)) return "—";
  return value.toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function formatGreek(value: number, digits = 3): string {
  if (!Number.isFinite(value)) return "—";
  const sign = value > 0 ? "+" : value < 0 ? "−" : "";
  return `${sign}${Math.abs(value).toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}`;
}

function computeDte(expiry: string): number {
  if (!expiry) return 0;
  const target = new Date(`${expiry}T00:00:00Z`).getTime();
  if (!Number.isFinite(target)) return 0;
  const now = new Date();
  const todayUtc = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  return Math.max(0, Math.ceil((target - todayUtc) / 86_400_000));
}

function SliderControl({
  label,
  value,
  min,
  max,
  step,
  display,
  sublabel,
  disabled,
  testId,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  display: string;
  sublabel?: string;
  disabled?: boolean;
  testId?: string;
  onChange: (value: number) => void;
}) {
  return (
    <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-[0.12em] text-[var(--ql-muted)]">
      <span className="flex items-center justify-between gap-2">
        <span>{label}</span>
        <span
          data-testid={testId ? `${testId}-value` : undefined}
          className="tabular-nums text-[11px] font-semibold normal-case tracking-normal text-[var(--ql-fg)]"
        >
          {display}
        </span>
      </span>
      <input
        type="range"
        aria-label={label}
        data-testid={testId}
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(Number(event.target.value))}
        className="h-1.5 w-full cursor-pointer accent-[var(--ql-accent)] disabled:cursor-not-allowed disabled:opacity-50"
      />
      {sublabel ? (
        <span className="tabular-nums text-[9px] font-medium normal-case tracking-normal text-[var(--ql-subtle)]">
          {sublabel}
        </span>
      ) : null}
    </label>
  );
}

function KpiTile({
  label,
  value,
  testId,
  tone,
  hint,
}: {
  label: string;
  value: string;
  testId?: string;
  tone?: "positive" | "negative" | "neutral";
  hint?: string;
}) {
  return (
    <div className="rounded-xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-2.5 py-2">
      <p className="text-[9px] font-semibold uppercase tracking-[0.12em] text-[var(--ql-muted)]">
        {label}
      </p>
      <p
        data-testid={testId}
        className={`tabular-nums mt-0.5 text-xs font-semibold ${
          tone === "positive"
            ? "text-[var(--ql-success)]"
            : tone === "negative"
              ? "text-[var(--ql-danger)]"
              : "text-[var(--ql-fg)]"
        }`}
      >
        {value}
      </p>
      {hint ? (
        <p className="mt-0.5 text-[9px] leading-3.5 text-[var(--ql-subtle)]">{hint}</p>
      ) : null}
    </div>
  );
}

function MarginCard({ margin }: { margin: MarginEstimate }) {
  return (
    <section
      data-testid="payoff-margin-card"
      className="flex flex-col gap-2 rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-semibold text-[var(--ql-fg)]">
          Estimated Margin (2026 SEBI rules)
        </h3>
        <span className="inline-flex rounded-full border border-[var(--ql-amber-border)] bg-[var(--ql-amber-soft)] px-2 py-0.5 text-[8px] font-bold uppercase tracking-[0.08em] text-[var(--ql-amber)]">
          Estimate · Not a broker margin
        </span>
      </div>

      {margin.expiry_day_extra_elm > 0 ? (
        <div
          data-testid="payoff-expiry-elm-banner"
          role="note"
          className="rounded-lg border border-[var(--ql-amber-border)] bg-[var(--ql-amber-soft)] px-2.5 py-1.5 text-[10px] font-semibold leading-4 text-[var(--ql-amber)]"
        >
          +2% Expiry-Day ELM applied to short index options expiring today
          (estimated {formatMoney(margin.expiry_day_extra_elm)}).
        </div>
      ) : null}

      {margin.calendar_benefit_lost_on_expiry ? (
        <div
          data-testid="payoff-calendar-banner"
          role="note"
          className="rounded-lg border border-[var(--ql-danger-border)] bg-[var(--ql-danger-soft)] px-2.5 py-1.5 text-[10px] font-semibold leading-4 text-[var(--ql-danger)]"
        >
          Calendar Spread Margin Benefit Removed on Expiry Day — applies to both
          index and single-stock derivatives when a leg expires today.
        </div>
      ) : null}

      <dl className="tabular-nums grid grid-cols-2 gap-x-3 gap-y-1 text-[10px]">
        <div className="flex items-center justify-between gap-2">
          <dt className="text-[var(--ql-muted)]">Upfront premium</dt>
          <dd className="font-medium text-[var(--ql-fg)]">
            {formatMoney(margin.upfront_premium_required)}
          </dd>
        </div>
        <div className="flex items-center justify-between gap-2">
          <dt className="text-[var(--ql-muted)]">Net credit</dt>
          <dd className="font-medium text-[var(--ql-success)]">
            {formatMoney(margin.net_credit_received)}
          </dd>
        </div>
        <div className="flex items-center justify-between gap-2">
          <dt className="text-[var(--ql-muted)]">Base SPAN + ELM</dt>
          <dd className="font-medium text-[var(--ql-fg)]">
            {formatMoney(margin.estimated_base_span_elm)}
          </dd>
        </div>
        <div className="flex items-center justify-between gap-2">
          <dt className="text-[var(--ql-muted)]">Expiry-day ELM</dt>
          <dd
            className={`font-medium ${
              margin.expiry_day_extra_elm > 0
                ? "text-[var(--ql-amber)]"
                : "text-[var(--ql-fg)]"
            }`}
          >
            {formatMoney(margin.expiry_day_extra_elm)}
          </dd>
        </div>
        <div className="col-span-2 mt-1 flex items-center justify-between gap-2 border-t border-[var(--ql-border)] pt-1.5">
          <dt className="text-[10px] font-semibold uppercase tracking-[0.1em] text-[var(--ql-muted)]">
            Total estimated margin
          </dt>
          <dd
            data-testid="payoff-margin-total"
            className="text-xs font-bold text-[var(--ql-fg)]"
          >
            {formatMoney(margin.total_estimated_margin)}
          </dd>
        </div>
      </dl>

      {margin.margin_warnings.length > 0 ? (
        <ul className="flex flex-col gap-0.5 text-[9px] leading-3.5 text-[var(--ql-muted)]">
          {margin.margin_warnings.map((warning) => (
            <li key={warning}>• {warning}</li>
          ))}
        </ul>
      ) : null}

      <p className="text-[9px] leading-3.5 text-[var(--ql-subtle)]">
        {margin.disclaimer}
      </p>
    </section>
  );
}

function CostsCard({ costs }: { costs: CostPreview }) {
  const rows: Array<{ label: string; value: number }> = [
    { label: "Brokerage (₹20/order leg)", value: costs.brokerage },
    { label: "STT (Budget 2026)", value: costs.stt },
    { label: "Exchange charges (NSE)", value: costs.exchange_charges },
    { label: "SEBI turnover charges", value: costs.sebi_charges },
    { label: "Stamp duty", value: costs.stamp_duty },
    { label: "GST (18%)", value: costs.gst },
  ];
  return (
    <section
      data-testid="payoff-costs-card"
      className="flex flex-col gap-2 rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-semibold text-[var(--ql-fg)]">
          2026 STT &amp; Charges Preview
        </h3>
        <span className="inline-flex rounded-full border border-[var(--ql-accent)] bg-[var(--ql-accent-soft)] px-2 py-0.5 text-[8px] font-bold uppercase tracking-[0.08em] text-[var(--ql-accent)]">
          Budget 2026 · STT 0.15% / 0.05%
        </span>
      </div>
      <dl className="tabular-nums flex flex-col gap-1 text-[10px]">
        {rows.map((row) => (
          <div key={row.label} className="flex items-center justify-between gap-2">
            <dt className="text-[var(--ql-muted)]">{row.label}</dt>
            <dd className="font-medium text-[var(--ql-fg)]">
              {formatMoney(row.value)}
            </dd>
          </div>
        ))}
        <div className="mt-1 flex items-center justify-between gap-2 border-t border-[var(--ql-border)] pt-1.5">
          <dt className="text-[10px] font-semibold uppercase tracking-[0.1em] text-[var(--ql-muted)]">
            Total round-trip charges
          </dt>
          <dd
            data-testid="payoff-total-charges"
            className="text-xs font-bold text-[var(--ql-fg)]"
          >
            {formatMoney(costs.total_charges)}
          </dd>
        </div>
      </dl>
      {costs.notes.length > 0 ? (
        <ul className="flex flex-col gap-0.5 text-[9px] leading-3.5 text-[var(--ql-muted)]">
          {costs.notes.map((note) => (
            <li key={note}>• {note}</li>
          ))}
        </ul>
      ) : null}
      <p className="text-[9px] leading-3.5 text-[var(--ql-subtle)]">{costs.disclaimer}</p>
    </section>
  );
}

export function StrategyBuilderDrawer({
  open,
  onClose,
  underlying,
  spot,
  expiry,
  availableExpiries,
  lotSize,
  rows,
  legs,
  onLegsChange,
  callWall,
  putWall,
}: StrategyBuilderDrawerProps) {
  const [presets, setPresets] = useState<StrategyPresetMeta[]>(FALLBACK_PRESETS);
  const [spotShift, setSpotShift] = useState(0);
  const [ivShift, setIvShift] = useState(0);
  const [daysForward, setDaysForward] = useState(0);
  const [result, setResult] = useState<PayoffSimulationResult | null>(null);
  const [simError, setSimError] = useState<string | null>(null);
  const [presetError, setPresetError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const legIdCounter = useRef(0);

  const dte = useMemo(() => computeDte(expiry), [expiry]);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    fetchPayoffPresets(controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return;
        if (response.data.length > 0) setPresets(response.data);
      })
      .catch(() => {
        // Offline/fallback metadata keeps presets usable without the API.
      });
    return () => controller.abort();
  }, [open]);

  useEffect(() => {
    if (daysForward > dte) setDaysForward(dte);
  }, [daysForward, dte]);

  const enabledLegs = useMemo(() => legs.filter((leg) => leg.enabled), [legs]);

  useEffect(() => {
    if (!open || enabledLegs.length === 0) {
      setResult(null);
      setSimError(null);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      const request: PayoffSimulationRequest = {
        underlying,
        spot,
        legs: enabledLegs.map((leg) => ({
          ...leg,
          lot_size: leg.lot_size ?? (lotSize > 0 ? lotSize : null),
        })),
        spot_shift_pct: spotShift,
        iv_shift_pct: ivShift,
        days_forward: daysForward,
        call_wall: callWall ?? null,
        put_wall: putWall ?? null,
      };
      setLoading(true);
      simulatePayoff(request, controller.signal)
        .then((response) => {
          if (controller.signal.aborted) return;
          setResult(response.data);
          setSimError(null);
          setLoading(false);
        })
        .catch((cause: unknown) => {
          if (controller.signal.aborted) return;
          setResult(null);
          setSimError(
            cause instanceof Error
              ? cause.message
              : "Payoff simulation could not be completed.",
          );
          setLoading(false);
        });
    }, 150);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [
    open,
    underlying,
    spot,
    enabledLegs,
    spotShift,
    ivShift,
    daysForward,
    lotSize,
    callWall,
    putWall,
  ]);

  const updateLeg = useCallback(
    (legId: string, patch: Partial<StrategyLeg>) => {
      onLegsChange(
        legs.map((leg) => (leg.leg_id === legId ? { ...leg, ...patch } : leg)),
      );
    },
    [legs, onLegsChange],
  );

  const removeLeg = useCallback(
    (legId: string) => {
      onLegsChange(legs.filter((leg) => leg.leg_id !== legId));
    },
    [legs, onLegsChange],
  );

  const applyPreset = useCallback(
    (presetId: string) => {
      const sortedExpiries = [...availableExpiries].sort();
      const near = expiry || sortedExpiries[0] || "";
      const far =
        sortedExpiries.find((item) => item > near) ??
        (sortedExpiries.length > 1 ? sortedExpiries[sortedExpiries.length - 1] : null);
      legIdCounter.current += 1;
      const built = buildLocalPresetLegs(
        presetId,
        spot,
        rows,
        near,
        far,
        lotSize,
        `p${legIdCounter.current}`,
      );
      if (!built.legs || built.error) {
        setPresetError(built.error ?? "Preset could not be applied.");
        return;
      }
      setPresetError(null);
      onLegsChange(built.legs);
    },
    [availableExpiries, expiry, spot, rows, lotSize, onLegsChange],
  );

  const resetSliders = useCallback(() => {
    setSpotShift(0);
    setIvShift(0);
    setDaysForward(0);
  }, []);

  if (!open) return null;

  const targetSpot = spot * (1 + spotShift / 100);
  const breakevenText =
    result && result.breakevens.length > 0
      ? result.breakevens
          .map((value) => formatPlainNumber(value, 0))
          .join(" / ")
      : "—";
  const maxProfitText = result
    ? result.unlimited_profit
      ? "Unlimited"
      : formatSignedMoney(result.max_profit)
    : "—";
  const maxLossText = result
    ? result.unlimited_loss
      ? "Unlimited"
      : formatSignedMoney(result.max_loss)
    : "—";

  return (
    <aside
      data-testid="strategy-builder-drawer"
      aria-label="Strategy Builder"
      className="flex min-w-0 flex-col gap-3 rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface)] p-3"
    >
      <header className="flex items-start justify-between gap-2">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-accent)]">
            Payoff &amp; Margin Engine
          </p>
          <h2 className="text-base font-semibold tracking-tight text-[var(--ql-fg)]">
            Strategy Builder
          </h2>
          <p className="mt-0.5 text-[10px] text-[var(--ql-muted)]">
            Multi-leg payoff, What-If T+0, Greeks, 2026 margin &amp; STT preview.
          </p>
        </div>
        <button
          type="button"
          aria-label="Close Strategy Builder"
          data-testid="close-strategy-builder"
          onClick={onClose}
          className="rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-1.5 text-[var(--ql-muted)] transition-colors hover:border-[var(--ql-accent)] hover:text-[var(--ql-accent)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
        >
          <X size={14} aria-hidden="true" />
        </button>
      </header>

      {/* Presets */}
      <section className="flex flex-col gap-1.5" aria-label="Strategy presets">
        <h3 className="text-[10px] font-semibold uppercase tracking-[0.12em] text-[var(--ql-muted)]">
          1-Click Presets
        </h3>
        <div className="grid grid-cols-2 gap-1.5">
          {presets.map((preset) => (
            <button
              key={preset.id}
              type="button"
              data-testid={`preset-${preset.id}`}
              title={`${preset.description} (${preset.bias})`}
              onClick={() => applyPreset(preset.id)}
              className="flex flex-col items-start gap-0.5 rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-2 py-1.5 text-left transition-colors hover:border-[var(--ql-accent)] hover:bg-[var(--ql-accent-soft)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
            >
              <span className="text-[10px] font-semibold text-[var(--ql-fg)]">
                {preset.name}
              </span>
              <span className="text-[8px] leading-3 text-[var(--ql-muted)]">
                {preset.bias}
              </span>
            </button>
          ))}
        </div>
        {presetError ? (
          <p role="alert" className="text-[10px] text-[var(--ql-danger)]">
            {presetError}
          </p>
        ) : null}
      </section>

      {/* Editable legs */}
      <section className="flex flex-col gap-1.5" aria-label="Strategy legs">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-[10px] font-semibold uppercase tracking-[0.12em] text-[var(--ql-muted)]">
            Legs ({legs.length})
          </h3>
          {legs.length > 0 ? (
            <button
              type="button"
              data-testid="clear-legs"
              onClick={() => {
                onLegsChange([]);
                setPresetError(null);
              }}
              className="rounded-md border border-[var(--ql-border)] px-1.5 py-0.5 text-[9px] font-semibold text-[var(--ql-muted)] transition-colors hover:border-[var(--ql-danger)] hover:text-[var(--ql-danger)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
            >
              Clear all
            </button>
          ) : null}
        </div>

        {legs.length === 0 ? (
          <div
            data-testid="legs-empty"
            className="rounded-xl border border-dashed border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-3 py-4 text-center text-[10px] leading-4 text-[var(--ql-muted)]"
          >
            Click <span className="font-semibold">B</span> or{" "}
            <span className="font-semibold">S</span> on any option-chain row, or
            apply a one-click preset above.
          </div>
        ) : (
          <div className="ql-scroll overflow-x-auto rounded-xl border border-[var(--ql-border)]">
            <table className="min-w-full border-collapse text-left text-[10px]">
              <thead className="bg-[var(--ql-surface-muted)] text-[8px] font-semibold uppercase tracking-[0.08em] text-[var(--ql-muted)]">
                <tr>
                  <th className="px-1.5 py-1.5 text-center">On</th>
                  <th className="px-1.5 py-1.5 text-left">Leg</th>
                  <th className="px-1.5 py-1.5 text-right">Lots</th>
                  <th className="px-1.5 py-1.5 text-right">Strike</th>
                  <th className="px-1.5 py-1.5 text-right">Price</th>
                  <th className="px-1.5 py-1.5 text-left">Expiry</th>
                  <th className="px-1.5 py-1.5 text-center">Del</th>
                </tr>
              </thead>
              <tbody>
                {legs.map((leg, index) => (
                  <tr
                    key={leg.leg_id}
                    data-testid={`strategy-leg-${index}`}
                    className="border-t border-[var(--ql-border)]"
                  >
                    <td className="px-1.5 py-1 text-center">
                      <input
                        type="checkbox"
                        aria-label={`Enable leg ${index + 1}`}
                        checked={leg.enabled}
                        onChange={(event) =>
                          updateLeg(leg.leg_id, { enabled: event.target.checked })
                        }
                        className="accent-[var(--ql-accent)]"
                      />
                    </td>
                    <td className="px-1.5 py-1">
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          data-testid={`leg-action-${index}`}
                          aria-label={`Flip action for leg ${index + 1}`}
                          title="Flip BUY / SELL"
                          onClick={() =>
                            updateLeg(leg.leg_id, {
                              action: leg.action === "BUY" ? "SELL" : "BUY",
                            })
                          }
                          className={`tabular-nums rounded-md border px-1.5 py-0.5 text-[9px] font-bold ${
                            leg.action === "BUY"
                              ? "border-[var(--ql-success-border)] bg-[var(--ql-success-soft)] text-[var(--ql-success)]"
                              : "border-[var(--ql-danger-border)] bg-[var(--ql-danger-soft)] text-[var(--ql-danger)]"
                          }`}
                        >
                          {leg.action}
                        </button>
                        <span className="rounded bg-[var(--ql-surface-muted)] px-1 py-0.5 text-[9px] font-semibold text-[var(--ql-fg)]">
                          {leg.instrument_type}
                        </span>
                      </div>
                      <p className="mt-0.5 text-[8px] text-[var(--ql-subtle)]">
                        Lot {leg.lot_size ?? lotSize}
                      </p>
                    </td>
                    <td className="px-1.5 py-1 text-right">
                      <input
                        type="number"
                        min={1}
                        step={1}
                        aria-label={`Lots for leg ${index + 1}`}
                        data-testid={`leg-lots-${index}`}
                        value={leg.lots}
                        onChange={(event) => {
                          const next = Math.max(
                            1,
                            Math.floor(Number(event.target.value) || 1),
                          );
                          updateLeg(leg.leg_id, { lots: next });
                        }}
                        className="tabular-nums w-11 rounded-md border border-[var(--ql-border)] bg-[var(--ql-surface)] px-1 py-0.5 text-right text-[10px] text-[var(--ql-fg)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
                      />
                    </td>
                    <td className="px-1.5 py-1 text-right">
                      <input
                        type="number"
                        min={0}
                        step="any"
                        aria-label={`Strike for leg ${index + 1}`}
                        data-testid={`leg-strike-${index}`}
                        disabled={leg.instrument_type === "FUT"}
                        value={leg.strike ?? ""}
                        onChange={(event) => {
                          const parsed = Number(event.target.value);
                          if (Number.isFinite(parsed) && parsed > 0) {
                            updateLeg(leg.leg_id, { strike: parsed });
                          }
                        }}
                        className="tabular-nums w-16 rounded-md border border-[var(--ql-border)] bg-[var(--ql-surface)] px-1 py-0.5 text-right text-[10px] text-[var(--ql-fg)] disabled:opacity-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
                      />
                    </td>
                    <td className="px-1.5 py-1 text-right">
                      <input
                        type="number"
                        min={0}
                        step="any"
                        aria-label={`Price for leg ${index + 1}`}
                        data-testid={`leg-price-${index}`}
                        value={leg.entry_price}
                        onChange={(event) => {
                          const parsed = Number(event.target.value);
                          if (Number.isFinite(parsed) && parsed >= 0) {
                            updateLeg(leg.leg_id, { entry_price: parsed });
                          }
                        }}
                        className="tabular-nums w-16 rounded-md border border-[var(--ql-border)] bg-[var(--ql-surface)] px-1 py-0.5 text-right text-[10px] text-[var(--ql-fg)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
                      />
                    </td>
                    <td className="px-1.5 py-1">
                      <input
                        type="date"
                        aria-label={`Expiry for leg ${index + 1}`}
                        data-testid={`leg-expiry-${index}`}
                        value={leg.expiry}
                        onChange={(event) => {
                          if (event.target.value) {
                            updateLeg(leg.leg_id, { expiry: event.target.value });
                          }
                        }}
                        className="tabular-nums w-[106px] rounded-md border border-[var(--ql-border)] bg-[var(--ql-surface)] px-1 py-0.5 text-[9px] text-[var(--ql-fg)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
                      />
                    </td>
                    <td className="px-1.5 py-1 text-center">
                      <button
                        type="button"
                        aria-label={`Remove leg ${index + 1}`}
                        data-testid={`leg-remove-${index}`}
                        onClick={() => removeLeg(leg.leg_id)}
                        className="rounded-md border border-transparent p-1 text-[var(--ql-muted)] transition-colors hover:border-[var(--ql-danger-border)] hover:bg-[var(--ql-danger-soft)] hover:text-[var(--ql-danger)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
                      >
                        <Trash2 size={11} aria-hidden="true" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* What-If sliders */}
      <section
        aria-label="What-If controls"
        className="flex flex-col gap-2 rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-3"
      >
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-[10px] font-semibold uppercase tracking-[0.12em] text-[var(--ql-muted)]">
            T+0 What-If Scenario
          </h3>
          <button
            type="button"
            data-testid="reset-what-if"
            onClick={resetSliders}
            className="inline-flex items-center gap-1 rounded-md border border-[var(--ql-border)] bg-[var(--ql-surface)] px-1.5 py-0.5 text-[9px] font-semibold text-[var(--ql-muted)] transition-colors hover:border-[var(--ql-accent)] hover:text-[var(--ql-accent)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
          >
            <RotateCcw size={10} aria-hidden="true" />
            Reset
          </button>
        </div>
        <SliderControl
          label="Target Spot %"
          testId="what-if-spot"
          value={spotShift}
          min={-10}
          max={10}
          step={0.5}
          display={`${spotShift >= 0 ? "+" : ""}${spotShift.toFixed(1)}%`}
          sublabel={`Scenario spot ${formatPlainNumber(targetSpot, 2)}`}
          onChange={setSpotShift}
        />
        <SliderControl
          label="IV Shift"
          testId="what-if-iv"
          value={ivShift}
          min={-10}
          max={10}
          step={0.5}
          display={`${ivShift >= 0 ? "+" : ""}${ivShift.toFixed(1)} pts`}
          onChange={setIvShift}
        />
        <SliderControl
          label="Days Forward"
          testId="what-if-days"
          value={daysForward}
          min={0}
          max={Math.max(dte, 1)}
          step={1}
          disabled={dte <= 0}
          display={`${daysForward.toFixed(0)} / ${dte} DTE`}
          onChange={setDaysForward}
        />
      </section>

      {simError ? (
        <div
          role="alert"
          className="rounded-xl border border-[var(--ql-danger-border)] bg-[var(--ql-danger-soft)] px-3 py-2 text-[10px] text-[var(--ql-danger)]"
        >
          {simError}
        </div>
      ) : null}

      {/* Chart */}
      <section className="rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-3">
        <PayoffChart
          result={result}
          spot={spot}
          callWall={callWall}
          putWall={putWall}
        />
        {loading ? (
          <p
            data-testid="payoff-simulating"
            className="mt-1 text-[9px] text-[var(--ql-muted)]"
          >
            Simulating…
          </p>
        ) : null}
      </section>

      {/* KPIs & Greeks */}
      {result ? (
        <>
          <section className="flex flex-col gap-1.5" aria-label="Payoff metrics">
            <div className="grid grid-cols-2 gap-1.5">
              <KpiTile
                label="Max Profit"
                testId="payoff-max-profit"
                value={maxProfitText}
                tone={result.unlimited_profit || (result.max_profit ?? 0) >= 0 ? "positive" : "negative"}
                hint={
                  result.net_cost_adjusted_max_profit !== null && !result.unlimited_profit
                    ? `Net of charges ${formatSignedMoney(result.net_cost_adjusted_max_profit)}`
                    : undefined
                }
              />
              <KpiTile
                label="Max Loss"
                testId="payoff-max-loss"
                value={maxLossText}
                tone={result.unlimited_loss || (result.max_loss ?? 0) < 0 ? "negative" : "positive"}
                hint={
                  result.net_cost_adjusted_max_loss !== null && !result.unlimited_loss
                    ? `Net of charges ${formatSignedMoney(result.net_cost_adjusted_max_loss)}`
                    : undefined
                }
              />
              <KpiTile
                label="Breakevens"
                testId="payoff-breakevens"
                value={breakevenText}
              />
              <KpiTile
                label="Probability of Profit"
                testId="payoff-pop"
                value={
                  result.pop_pct > 0
                    ? `${result.pop_pct.toFixed(1)}% / net ${result.pop_net_pct.toFixed(1)}%`
                    : "—"
                }
                hint="Gross / net of estimated charges"
              />
            </div>

            <div
              data-testid="payoff-greeks"
              className="tabular-nums grid grid-cols-4 gap-1.5 rounded-xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-2.5 py-2 text-center"
            >
              <div>
                <p className="text-[8px] font-semibold uppercase tracking-[0.1em] text-[var(--ql-muted)]">
                  Net Δ
                </p>
                <p className="text-[10px] font-semibold text-[var(--ql-fg)]">
                  {formatGreek(result.net_greeks.delta)}
                </p>
              </div>
              <div>
                <p className="text-[8px] font-semibold uppercase tracking-[0.1em] text-[var(--ql-muted)]">
                  Net Γ
                </p>
                <p className="text-[10px] font-semibold text-[var(--ql-fg)]">
                  {formatGreek(result.net_greeks.gamma, 4)}
                </p>
              </div>
              <div>
                <p className="text-[8px] font-semibold uppercase tracking-[0.1em] text-[var(--ql-muted)]">
                  Θ / day
                </p>
                <p className="text-[10px] font-semibold text-[var(--ql-fg)]">
                  {formatGreek(result.net_greeks.theta_daily, 2)}
                </p>
              </div>
              <div>
                <p className="text-[8px] font-semibold uppercase tracking-[0.1em] text-[var(--ql-muted)]">
                  Vega
                </p>
                <p className="text-[10px] font-semibold text-[var(--ql-fg)]">
                  {formatGreek(result.net_greeks.vega, 2)}
                </p>
              </div>
            </div>
            <p className="tabular-nums text-[9px] text-[var(--ql-subtle)]">
              Scenario spot {formatPlainNumber(result.shifted_spot, 2)} · nearest
              expiry {result.nearest_expiry}
            </p>
          </section>

          <MarginCard margin={result.margin} />
          <CostsCard costs={result.costs} />
        </>
      ) : null}
    </aside>
  );
}
