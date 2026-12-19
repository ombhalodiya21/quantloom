/**
 * F&O Command Center.
 *
 * Consumes `/api/fno/chain` and renders the enriched option-chain analytics:
 * summary metrics, per-strike GEX / OI profile, and the deep CE/PE chain table.
 * Strategy tools add inline B/S quick-add buttons on every CE/PE row and a docked
 * Strategy Builder drawer for multi-leg payoff, What-If, margin, and STT
 * simulation. The drawer stays closed until explicitly opened.
 */

import { RefreshCw } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { fetchOptionChain } from "../services/apiClient";
import type {
  ApiResponse,
  BuildupLabel,
  OptionChainPayload,
  OptionChainRow,
  OptionLegView,
  OptionType,
  StrategyAction,
  StrategyLeg,
} from "../types/workspace";
import { GexOiChart } from "./GexOiChart";
import { ProvenanceBadge } from "./ProvenanceBadge";
import { StrategyBuilderDrawer } from "./StrategyBuilderDrawer";

export const FNO_UNDERLYINGS: ReadonlyArray<{ id: string; label: string }> = [
  { id: "NFO:NIFTY", label: "NIFTY 50" },
  { id: "NFO:BANKNIFTY", label: "BANK NIFTY" },
  { id: "NFO:FINNIFTY", label: "FIN NIFTY" },
  { id: "NFO:MIDCPNIFTY", label: "MIDCP NIFTY" },
];

export interface OptionChainWorkspaceProps {
  /** Canonical underlying selected in the shell (defaults to NFO:NIFTY). */
  initialUnderlying?: string;
  /** Hook fired when the user selects a strike row. */
  onSelectStrike?: (strike: number, row: OptionChainRow) => void;
}

const NUMBER_FORMAT = new Intl.NumberFormat(undefined, {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

function formatNumber(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return value.toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function formatSigned(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const formatted = Math.abs(value).toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  if (value > 0) return `+${formatted}`;
  if (value < 0) return `−${formatted}`;
  return formatted;
}

function formatCompact(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const abs = Math.abs(value);
  if (abs >= 1_000_000_000) return `${(value / 1_000_000_000).toFixed(2)}B`;
  if (abs >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  if (abs >= 1_000) return `${(value / 1_000).toFixed(2)}K`;
  return value.toFixed(0);
}

function formatIv(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return `${(value * 100).toFixed(1)}%`;
}

function formatGex(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  if (Math.abs(value) >= 1_000_000_000) return `${(value / 1_000_000_000).toFixed(2)}B`;
  if (Math.abs(value) >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  return NUMBER_FORMAT.format(value);
}

function BuildupPill({ label }: { label: BuildupLabel | null }) {
  if (!label) return <span className="text-[var(--ql-subtle)]">—</span>;
  const tone =
    label === "Long Buildup" || label === "Short Covering"
      ? "border-[var(--ql-success-border)] bg-[var(--ql-success-soft)] text-[var(--ql-success)]"
      : label === "Short Buildup" || label === "Long Unwinding"
        ? "border-[var(--ql-danger-border)] bg-[var(--ql-danger-soft)] text-[var(--ql-danger)]"
        : "border-[var(--ql-border)] bg-[var(--ql-surface-muted)] text-[var(--ql-muted)]";
  return (
    <span
      className={`inline-flex whitespace-nowrap rounded-full border px-1.5 py-0.5 text-[9px] font-semibold leading-4 ${tone}`}
    >
      {label}
    </span>
  );
}

function SideCells({
  leg,
  side,
  strike,
  onQuickAdd,
}: {
  leg: OptionLegView | null;
  side: OptionType;
  strike: number;
  onQuickAdd: (side: OptionType, action: StrategyAction) => void;
}) {
  const cells =
    side === "CE"
      ? [
          formatCompact(leg?.open_interest),
          formatSigned(leg?.oi_change),
          formatCompact(leg?.volume),
          formatIv(leg?.iv),
          formatNumber(leg?.ltp),
          formatNumber(leg?.delta, 3),
          formatNumber(leg?.gamma, 4),
        ]
      : [
          formatNumber(leg?.delta, 3),
          formatNumber(leg?.gamma, 4),
          formatNumber(leg?.ltp),
          formatIv(leg?.iv),
          formatCompact(leg?.volume),
          formatSigned(leg?.oi_change),
          formatCompact(leg?.open_interest),
        ];
  return (
    <>
      {cells.map((value, index) => (
        <td
          key={`${side}-${index}`}
          className="tabular-nums whitespace-nowrap px-2 py-1.5 text-right text-[11px] text-[var(--ql-fg)]"
        >
          {value}
        </td>
      ))}
      <td className="px-2 py-1.5 text-center">
        <BuildupPill label={leg?.buildup ?? null} />
      </td>
      <td className="whitespace-nowrap px-1.5 py-1.5">
        <div className="flex items-center justify-center gap-1">
          <button
            type="button"
            aria-label={`Buy ${side} ${strike}`}
            title={`Buy ${side} ${strike}`}
            data-testid={`quick-buy-${side}-${strike}`}
            disabled={!leg}
            onClick={(event) => {
              event.stopPropagation();
              onQuickAdd(side, "BUY");
            }}
            onKeyDown={(event) => event.stopPropagation()}
            className="rounded-md border border-[var(--ql-success-border)] bg-[var(--ql-success-soft)] px-1.5 py-0.5 text-[9px] font-bold leading-3 text-[var(--ql-success)] transition-colors hover:brightness-110 focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] disabled:opacity-40"
          >
            B
          </button>
          <button
            type="button"
            aria-label={`Sell ${side} ${strike}`}
            title={`Sell ${side} ${strike}`}
            data-testid={`quick-sell-${side}-${strike}`}
            disabled={!leg}
            onClick={(event) => {
              event.stopPropagation();
              onQuickAdd(side, "SELL");
            }}
            onKeyDown={(event) => event.stopPropagation()}
            className="rounded-md border border-[var(--ql-danger-border)] bg-[var(--ql-danger-soft)] px-1.5 py-0.5 text-[9px] font-bold leading-3 text-[var(--ql-danger)] transition-colors hover:brightness-110 focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] disabled:opacity-40"
          >
            S
          </button>
        </div>
      </td>
    </>
  );
}

function SummaryCard({
  label,
  value,
  testId,
  tone,
}: {
  label: string;
  value: string;
  testId?: string;
  tone?: "positive" | "negative";
}) {
  return (
    <div className="rounded-xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-3 py-2">
      <p className="text-[9px] font-semibold uppercase tracking-[0.14em] text-[var(--ql-muted)]">
        {label}
      </p>
      <p
        data-testid={testId}
        className={`tabular-nums mt-0.5 text-sm font-semibold ${
          tone === "positive"
            ? "text-[var(--ql-success)]"
            : tone === "negative"
              ? "text-[var(--ql-danger)]"
              : "text-[var(--ql-fg)]"
        }`}
      >
        {value}
      </p>
    </div>
  );
}

export function OptionChainWorkspace({
  initialUnderlying = "NFO:NIFTY",
  onSelectStrike,
}: OptionChainWorkspaceProps) {
  const initial = initialUnderlying.trim().toUpperCase() || "NFO:NIFTY";
  const [underlying, setUnderlying] = useState(initial);
  const [expiry, setExpiry] = useState<string>("");
  const [reloadKey, setReloadKey] = useState(0);
  const [envelope, setEnvelope] = useState<ApiResponse<OptionChainPayload> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedStrike, setSelectedStrike] = useState<number | null>(null);
  const [legs, setLegs] = useState<StrategyLeg[]>([]);
  const [builderOpen, setBuilderOpen] = useState(false);
  const legIdCounter = useRef(0);

  const underlyingOptions = useMemo(() => {
    if (FNO_UNDERLYINGS.some((item) => item.id === initial)) {
      return FNO_UNDERLYINGS;
    }
    return [
      ...FNO_UNDERLYINGS,
      { id: initial, label: initial.split(":").pop() ?? initial },
    ];
  }, [initial]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    fetchOptionChain(underlying, expiry || undefined, controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return;
        setEnvelope(response);
        setLoading(false);
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return;
        setEnvelope(null);
        setError(
          cause instanceof Error ? cause.message : "Option chain could not be loaded.",
        );
        setLoading(false);
      });
    return () => controller.abort();
  }, [underlying, expiry, reloadKey]);

  const payload = envelope?.data ?? null;
  const activeExpiry = expiry || payload?.expiry_date || "";

  const expiries = useMemo(() => {
    const values = [...(payload?.available_expiries ?? [])];
    if (payload?.expiry_date && !values.includes(payload.expiry_date)) {
      values.unshift(payload.expiry_date);
    }
    return values.sort();
  }, [payload]);

  const handleUnderlyingChange = useCallback((next: string) => {
    setUnderlying(next);
    setExpiry("");
    setSelectedStrike(null);
    setEnvelope(null);
    setLegs([]);
    setBuilderOpen(false);
  }, []);

  const handleSelectRow = useCallback(
    (row: OptionChainRow) => {
      setSelectedStrike(row.strike);
      onSelectStrike?.(row.strike, row);
    },
    [onSelectStrike],
  );

  const handleQuickAdd = useCallback(
    (row: OptionChainRow, side: OptionType, action: StrategyAction) => {
      if (!payload) return;
      const legExpiry = activeExpiry || payload.expiry_date;
      if (!legExpiry) return;
      const legView = side === "CE" ? row.ce : row.pe;
      if (!legView) return;
      legIdCounter.current += 1;
      const nextLeg: StrategyLeg = {
        leg_id: `quick-${legIdCounter.current}-${row.strike}-${side}-${action}`,
        instrument_type: side,
        action,
        strike: row.strike,
        expiry: legExpiry,
        lots: 1,
        lot_size: payload.lot_size > 0 ? payload.lot_size : null,
        entry_price: Math.max(legView.ltp ?? 0, 0),
        iv: legView.iv ?? null,
        enabled: true,
      };
      setLegs((previous) => [...previous, nextLeg]);
      setBuilderOpen(true);
    },
    [payload, activeExpiry],
  );

  return (
    <section
      aria-labelledby="fno-workspace-heading"
      data-testid="option-chain-workspace"
      className="flex min-w-0 flex-col gap-3 rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface)] p-3 lg:p-4"
    >
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-accent)]">
            India F&amp;O · Deep Chain
          </p>
          <h2 id="fno-workspace-heading" className="text-lg font-semibold tracking-tight">
            F&amp;O Command Center
          </h2>
          <p className="mt-0.5 text-[11px] text-[var(--ql-muted)]">
            NSE option chain with Black-Scholes Greeks, OI buildups, max pain, and dealer GEX.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ProvenanceBadge provenance={envelope?.provenance ?? null} />
          <button
            type="button"
            data-testid="toggle-strategy-builder"
            aria-pressed={builderOpen}
            disabled={!payload}
            onClick={() => setBuilderOpen((previous) => !previous)}
            className={`rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] disabled:opacity-50 ${
              builderOpen
                ? "border-[var(--ql-accent)] bg-[var(--ql-accent-soft)] text-[var(--ql-accent)]"
                : "border-[var(--ql-border)] bg-[var(--ql-surface-muted)] hover:border-[var(--ql-accent)] hover:text-[var(--ql-accent)]"
            }`}
          >
            Strategy Builder
          </button>
          <button
            type="button"
            onClick={() => setReloadKey((key) => key + 1)}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-2.5 py-1.5 text-xs font-semibold transition-colors hover:border-[var(--ql-accent)] hover:text-[var(--ql-accent)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] disabled:opacity-50"
          >
            <RefreshCw size={12} aria-hidden="true" />
            {loading ? "Loading…" : "Refresh chain"}
          </button>
        </div>
      </header>

      <div className="flex flex-wrap items-end gap-3 rounded-xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-2.5">
        <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-[0.12em] text-[var(--ql-muted)]">
          Underlying
          <select
            aria-label="Underlying"
            value={underlying}
            onChange={(event) => handleUnderlyingChange(event.target.value)}
            className="rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2 py-1 text-xs font-medium normal-case tracking-normal text-[var(--ql-fg)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
          >
            {underlyingOptions.map((option) => (
              <option key={option.id} value={option.id}>
                {option.label} ({option.id})
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-[0.12em] text-[var(--ql-muted)]">
          Expiry
          <select
            aria-label="Expiry"
            value={activeExpiry}
            disabled={!payload || expiries.length === 0}
            onChange={(event) => setExpiry(event.target.value)}
            className="rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2 py-1 text-xs font-medium tabular-nums normal-case tracking-normal text-[var(--ql-fg)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] disabled:opacity-60"
          >
            {!payload ? <option value="">Nearest expiry</option> : null}
            {expiries.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </label>

        {payload ? (
          <p className="ml-auto text-[11px] text-[var(--ql-muted)]">
            Lot size{" "}
            <span className="tabular-nums font-semibold text-[var(--ql-fg)]">
              {payload.lot_size}
            </span>
            {" · "}
            {payload.delayed ? "NSE delayed quotes" : "NSE quotes"}
          </p>
        ) : null}
      </div>

      {envelope?.warnings.length ? (
        <ul
          role="status"
          className="flex flex-col gap-1 rounded-xl border border-[var(--ql-amber-border)] bg-[var(--ql-amber-soft)] px-3 py-2 text-[11px] leading-5 text-[var(--ql-amber)]"
        >
          {envelope.warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      ) : null}

      {error ? (
        <div
          role="alert"
          className="rounded-xl border border-[var(--ql-danger-border)] bg-[var(--ql-danger-soft)] px-3 py-3 text-xs text-[var(--ql-danger)]"
        >
          <p className="font-semibold">Option chain unavailable</p>
          <p className="mt-1">{error}</p>
        </div>
      ) : null}

      {loading && !payload ? (
        <div className="grid gap-2 sm:grid-cols-3 xl:grid-cols-6">
          {Array.from({ length: 6 }).map((_, index) => (
            <div
              key={index}
              className="h-14 animate-pulse rounded-xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)]"
            />
          ))}
        </div>
      ) : null}

      {payload ? (
        <div
          className={
            builderOpen
              ? "grid gap-3 xl:grid-cols-[minmax(0,1fr)_minmax(360px,440px)]"
              : "flex min-w-0 flex-col gap-3"
          }
        >
          <div className="flex min-w-0 flex-col gap-3">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
            <SummaryCard
              label="Spot"
              value={formatNumber(payload.spot)}
              testId="chain-spot"
            />
            <SummaryCard
              label="ATM strike"
              value={formatNumber(payload.atm_strike, 0)}
              testId="chain-atm-strike"
            />
            <SummaryCard
              label="ATM straddle"
              value={formatNumber(payload.atm_straddle_price)}
              testId="chain-straddle"
            />
            <SummaryCard
              label="Expected move"
              value={`${formatNumber(payload.expected_move_pct)}%`}
              testId="chain-expected-move"
            />
            <SummaryCard
              label="PCR (OI)"
              value={formatNumber(payload.pcr_oi)}
              testId="chain-pcr-oi"
              tone={payload.pcr_oi >= 1 ? "positive" : "negative"}
            />
            <SummaryCard
              label="PCR (Volume)"
              value={formatNumber(payload.pcr_volume)}
              testId="chain-pcr-volume"
            />
            <SummaryCard
              label="Max pain"
              value={formatNumber(payload.max_pain, 0)}
              testId="chain-max-pain"
            />
            <SummaryCard
              label="Call wall"
              value={
                payload.call_wall_strike === null
                  ? "—"
                  : formatNumber(payload.call_wall_strike, 0)
              }
              testId="chain-call-wall"
            />
            <SummaryCard
              label="Put wall"
              value={
                payload.put_wall_strike === null
                  ? "—"
                  : formatNumber(payload.put_wall_strike, 0)
              }
              testId="chain-put-wall"
            />
            <SummaryCard
              label="Zero-gamma flip"
              value={
                payload.zero_gamma_flip === null
                  ? "—"
                  : formatNumber(payload.zero_gamma_flip, 0)
              }
              testId="chain-zero-gamma"
            />
            <SummaryCard
              label="Total net GEX"
              value={formatGex(payload.total_net_gex)}
              testId="chain-net-gex"
              tone={payload.total_net_gex >= 0 ? "positive" : "negative"}
            />
            <SummaryCard
              label="25Δ IV skew"
              value={
                payload.iv_skew_25d === null
                  ? "—"
                  : `${(payload.iv_skew_25d * 100).toFixed(2)}%`
              }
              testId="chain-iv-skew"
            />
          </div>

          <div className="rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-3">
            <GexOiChart
              points={payload.gex_points}
              spot={payload.spot}
              atmStrike={payload.atm_strike}
            />
          </div>

          <div className="min-w-0 overflow-x-auto rounded-2xl border border-[var(--ql-border)] ql-scroll">
            <table className="min-w-full border-collapse text-left" data-testid="option-chain-table">
              <thead className="bg-[var(--ql-surface-muted)]">
                <tr className="border-b border-[var(--ql-border)]">
                  <th
                    colSpan={9}
                    scope="colgroup"
                    className="px-2 py-1.5 text-center text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--ql-success)]"
                  >
                    Call (CE)
                  </th>
                  <th
                    scope="col"
                    className="border-x border-[var(--ql-border)] px-2 py-1.5 text-center text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--ql-fg)]"
                  >
                    Strike
                  </th>
                  <th
                    colSpan={9}
                    scope="colgroup"
                    className="px-2 py-1.5 text-center text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--ql-danger)]"
                  >
                    Put (PE)
                  </th>
                </tr>
                <tr className="border-b border-[var(--ql-border)] text-[9px] font-semibold uppercase tracking-[0.08em] text-[var(--ql-muted)]">
                  {[
                    "OI",
                    "OI Δ",
                    "Volume",
                    "IV",
                    "LTP",
                    "Delta",
                    "Gamma",
                    "Buildup",
                    "Add",
                  ].map((label) => (
                    <th
                      key={`ce-${label}`}
                      scope="col"
                      className={`whitespace-nowrap px-2 py-1.5 ${
                        label === "Buildup" || label === "Add"
                          ? "text-center"
                          : "text-right"
                      }`}
                    >
                      {label}
                    </th>
                  ))}
                  <th
                    scope="col"
                    className="whitespace-nowrap border-x border-[var(--ql-border)] px-2 py-1.5 text-center"
                  >
                    {/* Strike header cell */}
                  </th>
                  <th scope="col" className="whitespace-nowrap px-2 py-1.5 text-right">
                    Delta
                  </th>
                  <th scope="col" className="whitespace-nowrap px-2 py-1.5 text-right">
                    Gamma
                  </th>
                  <th scope="col" className="whitespace-nowrap px-2 py-1.5 text-right">
                    LTP
                  </th>
                  <th scope="col" className="whitespace-nowrap px-2 py-1.5 text-right">
                    IV
                  </th>
                  <th scope="col" className="whitespace-nowrap px-2 py-1.5 text-right">
                    Volume
                  </th>
                  <th scope="col" className="whitespace-nowrap px-2 py-1.5 text-right">
                    OI Δ
                  </th>
                  <th scope="col" className="whitespace-nowrap px-2 py-1.5 text-right">
                    OI
                  </th>
                  <th scope="col" className="whitespace-nowrap px-2 py-1.5 text-center">
                    Buildup
                  </th>
                  <th scope="col" className="whitespace-nowrap px-2 py-1.5 text-center">
                    Add
                  </th>
                </tr>
              </thead>
              <tbody>
                {payload.rows.length === 0 ? (
                  <tr>
                    <td
                      colSpan={19}
                      className="px-3 py-6 text-center text-xs text-[var(--ql-muted)]"
                    >
                      No option contracts were returned for this expiry.
                    </td>
                  </tr>
                ) : null}
                {payload.rows.map((row) => {
                  const selected = selectedStrike === row.strike;
                  return (
                    <tr
                      key={row.strike}
                      data-testid={`chain-row-${row.strike}`}
                      data-selected={selected ? "true" : "false"}
                      tabIndex={0}
                      onClick={() => handleSelectRow(row)}
                      onKeyDown={(event) => {
                        if (event.key === "Enter" || event.key === " ") {
                          event.preventDefault();
                          handleSelectRow(row);
                        }
                      }}
                      className={`cursor-pointer border-b border-[var(--ql-border)] transition-colors last:border-b-0 focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[var(--ql-focus-ring)] ${
                        selected
                          ? "bg-[var(--ql-accent-soft)]"
                          : row.is_atm
                            ? "bg-[var(--ql-accent-soft)]/60"
                            : "hover:bg-[var(--ql-surface-muted)]"
                      }`}
                    >
                      <SideCells
                        leg={row.ce}
                        side="CE"
                        strike={row.strike}
                        onQuickAdd={(side, action) =>
                          handleQuickAdd(row, side, action)
                        }
                      />
                      <th
                        scope="row"
                        className="border-x border-[var(--ql-border)] px-2 py-1.5 text-center align-middle"
                      >
                        <span className="tabular-nums block text-xs font-semibold text-[var(--ql-fg)]">
                          {formatNumber(row.strike, 0)}
                        </span>
                        {row.is_atm ? (
                          <span className="mt-0.5 inline-flex rounded-full bg-[var(--ql-accent)] px-1.5 py-0.5 text-[8px] font-bold uppercase tracking-[0.08em] text-white">
                            ATM
                          </span>
                        ) : null}
                      </th>
                      <SideCells
                        leg={row.pe}
                        side="PE"
                        strike={row.strike}
                        onQuickAdd={(side, action) =>
                          handleQuickAdd(row, side, action)
                        }
                      />
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          </div>

          <StrategyBuilderDrawer
            open={builderOpen}
            onClose={() => setBuilderOpen(false)}
            underlying={payload.underlying || underlying}
            spot={payload.spot}
            expiry={activeExpiry}
            availableExpiries={expiries}
            lotSize={payload.lot_size}
            rows={payload.rows}
            legs={legs}
            onLegsChange={setLegs}
            callWall={payload.call_wall_strike}
            putWall={payload.put_wall_strike}
          />
        </div>
      ) : null}
    </section>
  );
}
