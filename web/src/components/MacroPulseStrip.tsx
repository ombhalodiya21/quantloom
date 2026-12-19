/**
 * Slim cross-asset Global Macro Driver Strip rendered below the TopBar.
 *
 * Shows DXY, US 10Y yield, Brent crude, USD/INR, India VIX, NIFTY, S&P 500,
 * and Bitcoin with signed change pills, a freshness dot, per-item provenance
 * tooltip, and one-click jump to the Command Center chart for tradable assets.
 */

import { useEffect, useState } from "react";

import { fetchMacroPulse } from "../services/apiClient";
import type { AssetClass, Freshness, MacroDriverItem } from "../types/workspace";

export const MACRO_STRIP_IDS: readonly string[] = [
  "IDX:DXY",
  "FRED:DGS10",
  "COMEX:BZ",
  "FX:USDINR",
  "IDX:INDIAVIX",
  "NFO:NIFTY",
  "IDX:SPX",
  "CRYPTO:BTCUSDT",
] as const;

export interface MacroPulseStripProps {
  /** Jump to the Command Center chart for a canonical instrument id. */
  onSelectSymbol?: (canonicalId: string) => void;
}

const FRESHNESS_DOT_CLASS: Record<Freshness | "missing", string> = {
  live: "bg-[var(--ql-success)]",
  cached: "bg-[var(--ql-accent)]",
  delayed: "bg-[var(--ql-amber)]",
  stale: "bg-[var(--ql-danger)]",
  missing: "bg-[var(--ql-border-strong)]",
};

function formatValue(item: MacroDriverItem): string {
  if (item.value === null || item.value === undefined || Number.isNaN(item.value)) {
    return "—";
  }
  const value = item.value;
  switch (item.unit) {
    case "%":
      return `${value.toFixed(2)}%`;
    case "INR":
      return value.toFixed(2);
    case "USD/bbl":
      return `$${value.toFixed(2)}`;
    case "USD":
      return `$${value.toLocaleString("en-US", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      })}`;
    default:
      return value.toLocaleString("en-US", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      });
  }
}

function formatChange(changePct: number | null): string {
  if (changePct === null || changePct === undefined || Number.isNaN(changePct)) {
    return "—";
  }
  const sign = changePct > 0 ? "+" : changePct < 0 ? "−" : "";
  return `${sign}${Math.abs(changePct).toFixed(2)}%`;
}

function changePillClass(changePct: number | null): string {
  if (changePct === null || changePct === undefined || Number.isNaN(changePct)) {
    return "border-[var(--ql-border)] bg-[var(--ql-surface-muted)] text-[var(--ql-subtle)]";
  }
  if (changePct > 0) {
    return "border-[var(--ql-success-border)] bg-[var(--ql-success-soft)] text-[var(--ql-success)]";
  }
  if (changePct < 0) {
    return "border-[var(--ql-danger-border)] bg-[var(--ql-danger-soft)] text-[var(--ql-danger)]";
  }
  return "border-[var(--ql-border)] bg-[var(--ql-surface-muted)] text-[var(--ql-muted)]";
}

interface DriverCellProps {
  item: MacroDriverItem;
  onSelectSymbol?: (canonicalId: string) => void;
}

function DriverCell({ item, onSelectSymbol }: DriverCellProps) {
  const tradable = Boolean(item.tradable && item.asset_class && onSelectSymbol);
  const valueText = formatValue(item);
  const changeText = formatChange(item.change_pct);
  const freshness = item.freshness ?? "missing";
  const changeClass = changePillClass(item.change_pct);

  const content = (
    <>
      <span className="flex shrink-0 items-center gap-1.5">
        <span
          data-testid={`macro-freshness-${item.canonical_id}`}
          aria-label={`Freshness ${freshness}`}
          title={`Freshness: ${freshness} · source: ${item.provenance.source}`}
          className={`inline-block h-1.5 w-1.5 shrink-0 rounded-full ${FRESHNESS_DOT_CLASS[freshness] ?? FRESHNESS_DOT_CLASS.missing}`}
        />
        <span className="text-[10px] font-semibold uppercase tracking-[0.08em] text-[var(--ql-muted)]">
          {item.label}
        </span>
      </span>
      <span className="ql-price text-[11px] font-semibold text-[var(--ql-fg)]">{valueText}</span>
      <span
        className={`ql-pnl inline-flex shrink-0 items-center rounded-full border px-1.5 py-0.5 text-[9px] font-semibold ${changeClass}`}
      >
        {changeText}
      </span>
    </>
  );

  const baseClass =
    "inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-transparent px-1.5 py-1";

  if (tradable) {
    return (
      <button
        type="button"
        data-testid={`macro-driver-${item.canonical_id}`}
        onClick={() => onSelectSymbol?.(item.canonical_id)}
        title={`${item.name} · Open ${item.symbol} chart`}
        aria-label={`${item.label} ${item.name} ${valueText} ${changeText}. Open chart`}
        className={`${baseClass} transition-colors hover:border-[var(--ql-border)] hover:bg-[var(--ql-surface-muted)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]`}
      >
        {content}
      </button>
    );
  }

  return (
    <div
      data-testid={`macro-driver-${item.canonical_id}`}
      title={`${item.name} · ${freshness} · ${item.provenance.source}`}
      className={baseClass}
    >
      {content}
    </div>
  );
}

export function resolveAssetClassFromCanonical(canonicalId: string): AssetClass | null {
  const venue = canonicalId.split(":")[0]?.toUpperCase();
  switch (venue) {
    case "NSE":
      return "india_equity";
    case "NFO":
      return "india_fno";
    case "IDX":
      return "global_index";
    case "COMEX":
    case "MCX":
      return "commodity";
    case "FX":
      return "forex";
    case "US":
      return "us_equity";
    case "CRYPTO":
      return "crypto";
    default:
      return null;
  }
}

export function MacroPulseStrip({ onSelectSymbol }: MacroPulseStripProps) {
  const [items, setItems] = useState<MacroDriverItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    let mounted = true;

    fetchMacroPulse(false, controller.signal)
      .then((envelope) => {
        if (!mounted) return;
        setItems(envelope.data ?? []);
        setError(null);
      })
      .catch((cause: unknown) => {
        if (!mounted || controller.signal.aborted) return;
        setItems([]);
        setError(cause instanceof Error ? cause.message : "Macro pulse unavailable.");
      })
      .finally(() => {
        if (mounted) setLoading(false);
      });

    return () => {
      mounted = false;
      controller.abort();
    };
  }, []);

  const byId = new Map(items.map((item) => [item.canonical_id, item]));
  const stripItems = MACRO_STRIP_IDS.map((canonicalId) => byId.get(canonicalId)).filter(
    (item): item is MacroDriverItem => item !== undefined,
  );
  // Preserve server-provided order for any additional fixture ids not in the
  // canonical strip list (useful for partial mocks in tests).
  for (const item of items) {
    if (!MACRO_STRIP_IDS.includes(item.canonical_id)) stripItems.push(item);
  }

  return (
    <section
      aria-label="Global macro driver strip"
      data-testid="macro-pulse-strip"
      className="border-b border-[var(--ql-border)] bg-[var(--ql-surface)]"
    >
      <div className="ql-scroll flex items-center gap-0.5 overflow-x-auto px-3 py-1 lg:px-4">
        <span className="shrink-0 pr-1 text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-subtle)]">
          Macro Pulse
        </span>
        {loading && stripItems.length === 0 ? (
          <span className="px-2 py-1 text-[11px] text-[var(--ql-muted)]">Loading macro drivers…</span>
        ) : null}
        {!loading && error && stripItems.length === 0 ? (
          <span
            className="px-2 py-1 text-[11px] text-[var(--ql-subtle)]"
            title={error}
          >
            Macro drivers unavailable
          </span>
        ) : null}
        {!loading && !error && stripItems.length === 0 ? (
          <span className="px-2 py-1 text-[11px] text-[var(--ql-subtle)]">No macro drivers</span>
        ) : null}
        {stripItems.map((item) => (
          <DriverCell key={item.canonical_id} item={item} onSelectSymbol={onSelectSymbol} />
        ))}
      </div>
    </section>
  );
}

export default MacroPulseStrip;
