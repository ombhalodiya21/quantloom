/**
 * Phase 8 India cash-market flow panel (Flow & Map tab).
 *
 * Two independent data panels, each with exactly one provenance badge:
 *  - `/api/india/flow/delivery`: delivery-% spikes versus a 20-session baseline
 *  - `/api/india/flow/fii-dii`: recent FII / DII cash-market net activity
 */

import { RefreshCw } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

import { fetchDeliveryFlow, fetchFiiDiiFlow } from "../services/apiClient";
import type {
  ApiResponse,
  DeliveryFlowItem,
  FiiDiiDay,
} from "../types/workspace";
import { ProvenanceBadge } from "./ProvenanceBadge";

export interface IndiaFlowPanelProps {
  initialMinSpike?: number;
  initialDays?: number;
}

const SPIKE_OPTIONS = [1.2, 1.5, 2.0, 3.0] as const;
const DAY_OPTIONS = [10, 20, 30] as const;

function formatNumber(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return value.toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function formatCompact(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const abs = Math.abs(value);
  if (abs >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  if (abs >= 1_000) return `${(value / 1_000).toFixed(2)}K`;
  return value.toFixed(0);
}

function formatCrore(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const formatted = Math.abs(value).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  if (value > 0) return `+₹${formatted} Cr`;
  if (value < 0) return `−₹${formatted} Cr`;
  return `₹${formatted} Cr`;
}

function netTone(value: number | null | undefined): string {
  if (value === null || value === undefined || value === 0) {
    return "text-[var(--ql-fg)]";
  }
  return value > 0 ? "text-[var(--ql-success)]" : "text-[var(--ql-danger)]";
}

function PanelState({
  loading,
  error,
  children,
}: {
  loading: boolean;
  error: string | null;
  children: ReactNode;
}) {
  if (error) {
    return (
      <div
        role="alert"
        className="rounded-xl border border-[var(--ql-danger-border)] bg-[var(--ql-danger-soft)] px-3 py-3 text-xs text-[var(--ql-danger)]"
      >
        {error}
      </div>
    );
  }
  if (loading) {
    return (
      <div className="flex flex-col gap-2" aria-busy="true">
        {Array.from({ length: 4 }).map((_, index) => (
          <div
            key={index}
            className="h-7 animate-pulse rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface-muted)]"
          />
        ))}
      </div>
    );
  }
  return <>{children}</>;
}

function PanelWarnings({ warnings }: { warnings: string[] }) {
  if (warnings.length === 0) return null;
  return (
    <ul
      role="status"
      className="flex flex-col gap-1 rounded-xl border border-[var(--ql-amber-border)] bg-[var(--ql-amber-soft)] px-3 py-2 text-[11px] leading-5 text-[var(--ql-amber)]"
    >
      {warnings.map((warning) => (
        <li key={warning}>{warning}</li>
      ))}
    </ul>
  );
}

export function IndiaFlowPanel({
  initialMinSpike = 1.5,
  initialDays = 20,
}: IndiaFlowPanelProps) {
  const [minSpike, setMinSpike] = useState(initialMinSpike);
  const [days, setDays] = useState(initialDays);
  const [deliveryReload, setDeliveryReload] = useState(0);
  const [fiiReload, setFiiReload] = useState(0);

  const [deliveryEnvelope, setDeliveryEnvelope] =
    useState<ApiResponse<DeliveryFlowItem[]> | null>(null);
  const [deliveryLoading, setDeliveryLoading] = useState(true);
  const [deliveryError, setDeliveryError] = useState<string | null>(null);

  const [fiiEnvelope, setFiiEnvelope] = useState<ApiResponse<FiiDiiDay[]> | null>(null);
  const [fiiLoading, setFiiLoading] = useState(true);
  const [fiiError, setFiiError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setDeliveryLoading(true);
    setDeliveryError(null);
    fetchDeliveryFlow(minSpike, 30, controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return;
        setDeliveryEnvelope(response);
        setDeliveryLoading(false);
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return;
        setDeliveryEnvelope(null);
        setDeliveryError(
          cause instanceof Error ? cause.message : "Delivery flow could not be loaded.",
        );
        setDeliveryLoading(false);
      });
    return () => controller.abort();
  }, [minSpike, deliveryReload]);

  useEffect(() => {
    const controller = new AbortController();
    setFiiLoading(true);
    setFiiError(null);
    fetchFiiDiiFlow(days, controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return;
        setFiiEnvelope(response);
        setFiiLoading(false);
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return;
        setFiiEnvelope(null);
        setFiiError(
          cause instanceof Error ? cause.message : "FII / DII activity could not be loaded.",
        );
        setFiiLoading(false);
      });
    return () => controller.abort();
  }, [days, fiiReload]);

  const refreshDelivery = useCallback(() => setDeliveryReload((key) => key + 1), []);
  const refreshFii = useCallback(() => setFiiReload((key) => key + 1), []);

  const deliveryRows = deliveryEnvelope?.data ?? [];
  const fiiRows = fiiEnvelope?.data ?? [];

  const latestFii = useMemo(() => {
    if (fiiRows.length === 0) return null;
    return [...fiiRows].sort((a, b) => a.trade_date.localeCompare(b.trade_date)).at(-1) ?? null;
  }, [fiiRows]);

  return (
    <section
      aria-labelledby="india-flow-heading"
      data-testid="india-flow-panel"
      className="flex flex-col gap-4"
    >
      <header className="flex flex-wrap items-end justify-between gap-2 rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface)] p-4">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-accent)]">
            India Equities · Participation Flow
          </p>
          <h2 id="india-flow-heading" className="text-xl font-semibold tracking-tight">
            Cash-Market Delivery &amp; Institutional Flow
          </h2>
          <p className="mt-1 max-w-2xl text-xs leading-5 text-[var(--ql-muted)]">
            Delivery-volume spikes are compared with each symbol&apos;s trailing 20-session average.
            FII and DII activity is reported in ₹ Crore from NSE cash-market data.
          </p>
        </div>
        {latestFii ? (
          <div className="flex flex-wrap gap-2 text-[11px]">
            <span className="rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-2.5 py-1.5">
              Latest FII net{" "}
              <span className={`tabular-nums font-semibold ${netTone(latestFii.fii_net_cr)}`}>
                {formatCrore(latestFii.fii_net_cr)}
              </span>
            </span>
            <span className="rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-2.5 py-1.5">
              Latest DII net{" "}
              <span className={`tabular-nums font-semibold ${netTone(latestFii.dii_net_cr)}`}>
                {formatCrore(latestFii.dii_net_cr)}
              </span>
            </span>
          </div>
        ) : null}
      </header>

      <div className="grid gap-4 xl:grid-cols-2">
        {/* ---------------------------------------------------------------- */}
        {/* Delivery spikes                                                   */}
        {/* ---------------------------------------------------------------- */}
        <section
          aria-labelledby="delivery-flow-heading"
          className="flex min-w-0 flex-col gap-3 rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface)] p-3 lg:p-4"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 id="delivery-flow-heading" className="text-sm font-semibold">
                Delivery spikes
              </h3>
              <p className="text-[11px] text-[var(--ql-muted)]">
                Latest delivery % versus trailing 20-session baseline
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <ProvenanceBadge provenance={deliveryEnvelope?.provenance ?? null} />
              <button
                type="button"
                onClick={refreshDelivery}
                disabled={deliveryLoading}
                aria-label="Refresh delivery flow"
                title="Refresh delivery flow"
                className="rounded-lg border border-[var(--ql-border)] p-1.5 text-[var(--ql-muted)] transition-colors hover:border-[var(--ql-accent)] hover:text-[var(--ql-fg)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] disabled:opacity-50"
              >
                <RefreshCw size={12} aria-hidden="true" />
              </button>
            </div>
          </div>

          <label className="flex items-center gap-2 text-[11px] text-[var(--ql-muted)]">
            Min spike ratio
            <select
              aria-label="Min spike ratio"
              value={minSpike}
              onChange={(event) => setMinSpike(Number(event.target.value))}
              className="tabular-nums rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-2 py-1 text-xs font-medium text-[var(--ql-fg)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
            >
              {SPIKE_OPTIONS.map((value) => (
                <option key={value} value={value}>
                  {value.toFixed(1)}×
                </option>
              ))}
            </select>
          </label>

          <PanelWarnings warnings={deliveryEnvelope?.warnings ?? []} />

          <PanelState loading={deliveryLoading} error={deliveryError}>
            {deliveryRows.length === 0 ? (
              <p className="rounded-xl border border-dashed border-[var(--ql-border)] px-3 py-6 text-center text-xs text-[var(--ql-muted)]">
                No delivery spikes at or above {minSpike.toFixed(1)}× the 20-session baseline.
              </p>
            ) : (
              <div className="min-w-0 overflow-x-auto rounded-xl border border-[var(--ql-border)] ql-scroll">
                <table className="min-w-full border-collapse text-left" data-testid="delivery-table">
                  <thead className="bg-[var(--ql-surface-muted)] text-[9px] font-semibold uppercase tracking-[0.08em] text-[var(--ql-muted)]">
                    <tr>
                      <th scope="col" className="px-2 py-1.5">Symbol</th>
                      <th scope="col" className="px-2 py-1.5">Date</th>
                      <th scope="col" className="px-2 py-1.5 text-right">Close</th>
                      <th scope="col" className="px-2 py-1.5 text-right">Delivery %</th>
                      <th scope="col" className="px-2 py-1.5 text-right">20D Avg %</th>
                      <th scope="col" className="px-2 py-1.5 text-right">Spike</th>
                      <th scope="col" className="px-2 py-1.5 text-right">Turnover</th>
                      <th scope="col" className="px-2 py-1.5 text-right">Traded Qty</th>
                      <th scope="col" className="px-2 py-1.5 text-right">Deliverable</th>
                    </tr>
                  </thead>
                  <tbody>
                    {deliveryRows.map((row) => (
                      <tr
                        key={`${row.canonical_id}-${row.trade_date}`}
                        data-testid={`delivery-row-${row.symbol}`}
                        className="border-t border-[var(--ql-border)]"
                      >
                        <td className="whitespace-nowrap px-2 py-1.5 text-xs font-semibold">
                          {row.symbol}
                        </td>
                        <td className="tabular-nums whitespace-nowrap px-2 py-1.5 text-[11px] text-[var(--ql-muted)]">
                          {row.trade_date}
                        </td>
                        <td className="tabular-nums whitespace-nowrap px-2 py-1.5 text-right text-[11px]">
                          {formatNumber(row.close)}
                        </td>
                        <td className="tabular-nums whitespace-nowrap px-2 py-1.5 text-right text-[11px] font-semibold">
                          {formatNumber(row.delivery_pct)}%
                        </td>
                        <td className="tabular-nums whitespace-nowrap px-2 py-1.5 text-right text-[11px] text-[var(--ql-muted)]">
                          {formatNumber(row.avg_20d_delivery_pct)}%
                        </td>
                        <td className="tabular-nums whitespace-nowrap px-2 py-1.5 text-right">
                          <span
                            className={`inline-flex rounded-full border px-1.5 py-0.5 text-[10px] font-semibold ${
                              row.is_spike
                                ? "border-[var(--ql-success-border)] bg-[var(--ql-success-soft)] text-[var(--ql-success)]"
                                : "border-[var(--ql-border)] bg-[var(--ql-surface-muted)] text-[var(--ql-muted)]"
                            }`}
                          >
                            {row.spike_ratio.toFixed(2)}×
                          </span>
                        </td>
                        <td className="tabular-nums whitespace-nowrap px-2 py-1.5 text-right text-[11px]">
                          ₹{formatNumber(row.turnover_cr)} Cr
                        </td>
                        <td className="tabular-nums whitespace-nowrap px-2 py-1.5 text-right text-[11px] text-[var(--ql-muted)]">
                          {formatCompact(row.traded_qty)}
                        </td>
                        <td className="tabular-nums whitespace-nowrap px-2 py-1.5 text-right text-[11px] text-[var(--ql-muted)]">
                          {formatCompact(row.deliverable_qty)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </PanelState>
        </section>

        {/* ---------------------------------------------------------------- */}
        {/* FII / DII activity                                                */}
        {/* ---------------------------------------------------------------- */}
        <section
          aria-labelledby="fii-dii-heading"
          className="flex min-w-0 flex-col gap-3 rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface)] p-3 lg:p-4"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 id="fii-dii-heading" className="text-sm font-semibold">
                FII / DII activity
              </h3>
              <p className="text-[11px] text-[var(--ql-muted)]">
                Daily net cash-market flows in ₹ Crore
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <ProvenanceBadge provenance={fiiEnvelope?.provenance ?? null} />
              <button
                type="button"
                onClick={refreshFii}
                disabled={fiiLoading}
                aria-label="Refresh FII DII flow"
                title="Refresh FII DII flow"
                className="rounded-lg border border-[var(--ql-border)] p-1.5 text-[var(--ql-muted)] transition-colors hover:border-[var(--ql-accent)] hover:text-[var(--ql-fg)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] disabled:opacity-50"
              >
                <RefreshCw size={12} aria-hidden="true" />
              </button>
            </div>
          </div>

          <label className="flex items-center gap-2 text-[11px] text-[var(--ql-muted)]">
            History window
            <select
              aria-label="History window"
              value={days}
              onChange={(event) => setDays(Number(event.target.value))}
              className="tabular-nums rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-2 py-1 text-xs font-medium text-[var(--ql-fg)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
            >
              {DAY_OPTIONS.map((value) => (
                <option key={value} value={value}>
                  {value} sessions
                </option>
              ))}
            </select>
          </label>

          <PanelWarnings warnings={fiiEnvelope?.warnings ?? []} />

          <PanelState loading={fiiLoading} error={fiiError}>
            {fiiRows.length === 0 ? (
              <p className="rounded-xl border border-dashed border-[var(--ql-border)] px-3 py-6 text-center text-xs text-[var(--ql-muted)]">
                No FII / DII activity history is available yet.
              </p>
            ) : (
              <div className="min-w-0 overflow-x-auto rounded-xl border border-[var(--ql-border)] ql-scroll">
                <table className="min-w-full border-collapse text-left" data-testid="fii-dii-table">
                  <thead className="bg-[var(--ql-surface-muted)] text-[9px] font-semibold uppercase tracking-[0.08em] text-[var(--ql-muted)]">
                    <tr>
                      <th scope="col" className="px-2 py-1.5">Date</th>
                      <th scope="col" className="px-2 py-1.5 text-right">FII Net</th>
                      <th scope="col" className="px-2 py-1.5 text-right">DII Net</th>
                      <th scope="col" className="px-2 py-1.5 text-right">Combined Net</th>
                      <th scope="col" className="px-2 py-1.5 text-right">FII Sell</th>
                      <th scope="col" className="px-2 py-1.5 text-right">DII Sell</th>
                    </tr>
                  </thead>
                  <tbody>
                    {fiiRows.map((row) => {
                      const combined = row.fii_net_cr + row.dii_net_cr;
                      return (
                        <tr
                          key={row.trade_date}
                          data-testid={`fii-dii-row-${row.trade_date}`}
                          className="border-t border-[var(--ql-border)]"
                        >
                          <td className="tabular-nums whitespace-nowrap px-2 py-1.5 text-[11px] font-medium">
                            {row.trade_date}
                          </td>
                          <td
                            className={`tabular-nums whitespace-nowrap px-2 py-1.5 text-right text-[11px] font-semibold ${netTone(row.fii_net_cr)}`}
                          >
                            {formatCrore(row.fii_net_cr)}
                          </td>
                          <td
                            className={`tabular-nums whitespace-nowrap px-2 py-1.5 text-right text-[11px] font-semibold ${netTone(row.dii_net_cr)}`}
                          >
                            {formatCrore(row.dii_net_cr)}
                          </td>
                          <td
                            className={`tabular-nums whitespace-nowrap px-2 py-1.5 text-right text-[11px] ${netTone(combined)}`}
                          >
                            {formatCrore(combined)}
                          </td>
                          <td className="tabular-nums whitespace-nowrap px-2 py-1.5 text-right text-[11px] text-[var(--ql-muted)]">
                            {row.fii_sell_cr === null
                              ? "—"
                              : `₹${formatNumber(row.fii_sell_cr)} Cr`}
                          </td>
                          <td className="tabular-nums whitespace-nowrap px-2 py-1.5 text-right text-[11px] text-[var(--ql-muted)]">
                            {row.dii_sell_cr === null
                              ? "—"
                              : `₹${formatNumber(row.dii_sell_cr)} Cr`}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </PanelState>
        </section>
      </div>
    </section>
  );
}
