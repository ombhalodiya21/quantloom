/**
 * Equity Fundamentals, Forensic Quality and Valuation panel.
 *
 * Docked inside `IntelligenceDock` beside the Command Center chart. Loads
 * normalized annual/quarterly statements, key ratios, deterministic forensic
 * flags, historical valuation bands, and same-sector peers from
 * `/api/fundamentals/{canonical_id}`. Non-equity instruments render a clean
 * informational note instead of an error.
 */

import { RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import {
  fetchFundamentalPeers,
  fetchFundamentals,
} from "../services/apiClient";
import type {
  FinancialPeriod,
  ForensicFlag,
  ForensicSeverity,
  FundamentalsPayload,
  KeyRatios,
  PeerRow,
  Provenance,
  ValuationBand,
  ValuationZone,
} from "../types/workspace";
import { ProvenanceBadge } from "./ProvenanceBadge";

export interface FundamentalsPanelProps {
  /** Active canonical instrument id, e.g. ``NSE:TCS``. */
  canonicalId: string;
  /** Optional display symbol/name for the panel header. */
  symbol?: string;
}

const SEVERITY_LABEL: Record<ForensicSeverity, string> = {
  pass: "PASS",
  watch: "WATCH",
  red_flag: "RED FLAG",
  na: "N/A",
};

const SEVERITY_CLASS: Record<ForensicSeverity, string> = {
  pass: "border-[var(--ql-success-border)] bg-[var(--ql-success-soft)] text-[var(--ql-success)]",
  watch: "border-[var(--ql-amber-border)] bg-[var(--ql-amber-soft)] text-[var(--ql-amber)]",
  red_flag: "border-[var(--ql-danger-border)] bg-[var(--ql-danger-soft)] text-[var(--ql-danger)]",
  na: "border-[var(--ql-border)] bg-[var(--ql-surface-muted)] text-[var(--ql-muted)]",
};

const ZONE_LABEL: Record<ValuationZone, string> = {
  undervalued: "UNDERVALUED",
  fair: "FAIR",
  stretched: "STRETCHED",
  na: "N/A",
};

const ZONE_CLASS: Record<ValuationZone, string> = {
  undervalued: "border-[var(--ql-success-border)] bg-[var(--ql-success-soft)] text-[var(--ql-success)]",
  fair: "border-[var(--ql-amber-border)] bg-[var(--ql-amber-soft)] text-[var(--ql-amber)]",
  stretched: "border-[var(--ql-danger-border)] bg-[var(--ql-danger-soft)] text-[var(--ql-danger)]",
  na: "border-[var(--ql-border)] bg-[var(--ql-surface-muted)] text-[var(--ql-muted)]",
};

function isFiniteNumber(value: number | null | undefined): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function formatNumber(value: number | null | undefined, digits = 1): string {
  if (!isFiniteNumber(value)) return "—";
  return value.toLocaleString("en-US", {
    minimumFractionDigits: 0,
    maximumFractionDigits: digits,
  });
}

function formatMoney(value: number | null | undefined): string {
  return formatNumber(value, 1);
}

function formatEps(value: number | null | undefined): string {
  if (!isFiniteNumber(value)) return "—";
  return value.toFixed(2);
}

function formatPct(value: number | null | undefined): string {
  if (!isFiniteNumber(value)) return "N/A";
  return `${value.toFixed(1)}%`;
}

function formatX(value: number | null | undefined): string {
  if (!isFiniteNumber(value)) return "N/A";
  return `${value.toFixed(2)}x`;
}

function isBankingSector(data: FundamentalsPayload): boolean {
  const leverage = data.forensic_flags.find(
    (flag) => flag.code === "LEVERAGE_SOLVENCY",
  );
  if (
    leverage &&
    leverage.severity === "na" &&
    /bank|financ/i.test(`${leverage.value_display} ${leverage.explanation}`)
  ) {
    return true;
  }
  return Boolean(data.sector && /bank|financ/i.test(data.sector));
}

function clampPercent(value: number): number {
  return Math.max(0, Math.min(100, value));
}

function formatOrdinal(value: number): string {
  const rounded = Math.round(value);
  const mod100 = Math.abs(rounded) % 100;
  const mod10 = Math.abs(rounded) % 10;
  if (mod100 >= 11 && mod100 <= 13) return `${rounded}th`;
  if (mod10 === 1) return `${rounded}st`;
  if (mod10 === 2) return `${rounded}nd`;
  if (mod10 === 3) return `${rounded}rd`;
  return `${rounded}th`;
}

function bandPosition(value: number | null, min: number, max: number): number | null {
  if (!isFiniteNumber(value)) return null;
  if (max <= min) return 50;
  return clampPercent(((value - min) / (max - min)) * 100);
}

function ValuationBandRow({ band }: { band: ValuationBand }) {
  const usable =
    band.zone !== "na" &&
    isFiniteNumber(band.min_val) &&
    isFiniteNumber(band.max_val) &&
    isFiniteNumber(band.current);

  if (!usable) {
    return (
      <div
        data-testid={`valuation-band-${band.metric}`}
        className="rounded-xl border border-dashed border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-3"
      >
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-semibold">{band.metric.replace("_", "/")}</span>
          <span className={`rounded-full border px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-[0.08em] ${ZONE_CLASS.na}`}>
            {ZONE_LABEL.na}
          </span>
        </div>
        <p className="mt-1 text-[11px] leading-4 text-[var(--ql-muted)]">
          Insufficient price history for a historical valuation band.
        </p>
      </div>
    );
  }

  const min = band.min_val as number;
  const max = band.max_val as number;
  const current = band.current as number;
  const minusPos = bandPosition(band.minus_1sd, min, max);
  const plusPos = bandPosition(band.plus_1sd, min, max);
  const medianPos = bandPosition(band.median, min, max);
  const currentPos = bandPosition(current, min, max) ?? 50;
  const fairStart = minusPos ?? 25;
  const fairEnd = plusPos ?? 75;
  const percentile = isFiniteNumber(band.percentile_rank)
    ? `${formatOrdinal(band.percentile_rank)} pct`
    : "N/A";

  return (
    <div
      data-testid={`valuation-band-${band.metric}`}
      className="rounded-xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-semibold">{band.metric.replace("_", "/")}</span>
        <span className={`rounded-full border px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-[0.08em] ${ZONE_CLASS[band.zone]}`}>
          {ZONE_LABEL[band.zone]}
        </span>
      </div>

      <div className="mt-2 flex flex-wrap items-baseline gap-x-2 gap-y-1 text-[11px] text-[var(--ql-muted)]">
        <span className="ql-num text-sm font-semibold text-[var(--ql-fg)]">
          {formatX(current)}
        </span>
        <span className="ql-num">Current</span>
        <span aria-hidden="true" className="opacity-40">·</span>
        <span className="ql-num">{percentile}</span>
        <span aria-hidden="true" className="opacity-40">·</span>
        <span className="ql-num">Median {formatX(band.median)}</span>
      </div>

      <div
        role="img"
        aria-label={`${band.metric} historical valuation band: current ${formatX(current)}, zone ${band.zone}, ${percentile}`}
        className="relative mt-3 h-6 w-full"
      >
        <div className="absolute inset-x-0 top-2 h-2.5 overflow-hidden rounded-full border border-[var(--ql-border)] bg-[var(--ql-surface)]">
          <div
            className="absolute inset-y-0 left-0 bg-[var(--ql-success-soft)]"
            style={{ width: `${fairStart}%` }}
          />
          <div
            className="absolute inset-y-0 bg-[var(--ql-amber-soft)]"
            style={{ left: `${fairStart}%`, width: `${Math.max(0, fairEnd - fairStart)}%` }}
          />
          <div
            className="absolute inset-y-0 right-0 bg-[var(--ql-danger-soft)]"
            style={{ left: `${fairEnd}%` }}
          />
        </div>
        {medianPos !== null ? (
          <span
            aria-hidden="true"
            title={`Median ${formatX(band.median)}`}
            className="absolute top-1 h-[18px] w-px bg-[var(--ql-border-strong)]"
            style={{ left: `${medianPos}%` }}
          />
        ) : null}
        <span
          aria-hidden="true"
          data-testid={`valuation-band-current-${band.metric}`}
          title={`Current ${formatX(current)}`}
          className="absolute top-0 h-4 w-1 -translate-x-1/2 rounded-full bg-[var(--ql-accent)] shadow-sm"
          style={{ left: `${currentPos}%` }}
        />
      </div>

      <div className="mt-1 flex items-center justify-between gap-2 text-[10px] text-[var(--ql-subtle)]">
        <span className="ql-num">{formatX(min)}</span>
        <span className="ql-num">-1σ {formatX(band.minus_1sd)}</span>
        <span className="ql-num">+1σ {formatX(band.plus_1sd)}</span>
        <span className="ql-num">{formatX(max)}</span>
      </div>
    </div>
  );
}

function PeriodTable({
  caption,
  periods,
  kind,
}: {
  caption: string;
  periods: FinancialPeriod[];
  kind: "annual" | "quarterly";
}) {
  const ordered = [...periods].sort((a, b) =>
    b.period_end.localeCompare(a.period_end),
  );

  return (
    <section
      aria-labelledby={`fundamentals-${kind}-heading`}
      className="rounded-xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-3"
    >
      <div className="flex items-center justify-between gap-2">
        <h3
          id={`fundamentals-${kind}-heading`}
          className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-muted)]"
        >
          {caption}
        </h3>
        <span className="ql-num text-[10px] text-[var(--ql-subtle)]">
          {ordered.length} period{ordered.length === 1 ? "" : "s"}
        </span>
      </div>

      {ordered.length === 0 ? (
        <p className="mt-2 text-[11px] text-[var(--ql-muted)]">No statement periods available.</p>
      ) : (
        <div className="ql-scroll mt-2 overflow-x-auto">
          <table
            data-testid={`fundamentals-${kind}-table`}
            className="w-full min-w-[520px] border-collapse text-left text-[11px]"
          >
            <thead>
              <tr className="border-b border-[var(--ql-border)] text-[10px] uppercase tracking-[0.08em] text-[var(--ql-subtle)]">
                <th scope="col" className="py-1.5 pr-2 font-semibold">Period</th>
                <th scope="col" className="py-1.5 px-2 text-right font-semibold">Revenue</th>
                <th scope="col" className="py-1.5 px-2 text-right font-semibold">EBITDA</th>
                <th scope="col" className="py-1.5 px-2 text-right font-semibold">Net Income</th>
                <th scope="col" className="py-1.5 px-2 text-right font-semibold">EPS</th>
                <th scope="col" className="py-1.5 px-2 text-right font-semibold">OCF</th>
                <th scope="col" className="py-1.5 pl-2 text-right font-semibold">FCF</th>
              </tr>
            </thead>
            <tbody>
              {ordered.map((period) => (
                <tr
                  key={`${kind}-${period.period_end}`}
                  data-testid={`${kind}-row-${period.period_end}`}
                  className="border-b border-[var(--ql-border)]/60 last:border-b-0"
                >
                  <th scope="row" className="ql-num py-1.5 pr-2 text-left font-medium text-[var(--ql-fg)]">
                    {period.period_end}
                  </th>
                  <td className="ql-num py-1.5 px-2 text-right">{formatMoney(period.revenue)}</td>
                  <td className="ql-num py-1.5 px-2 text-right">{formatMoney(period.ebitda)}</td>
                  <td className="ql-num py-1.5 px-2 text-right">{formatMoney(period.net_income)}</td>
                  <td className="ql-num py-1.5 px-2 text-right">{formatEps(period.eps)}</td>
                  <td className="ql-num py-1.5 px-2 text-right">{formatMoney(period.operating_cash_flow)}</td>
                  <td className="ql-num py-1.5 pl-2 text-right">{formatMoney(period.free_cash_flow)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function RatioCell({
  ratio,
  label,
  value,
  hint,
}: {
  ratio: keyof KeyRatios;
  label: string;
  value: string;
  hint?: string;
}) {
  return (
    <div
      data-testid={`ratio-${ratio}`}
      className="rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2.5 py-2"
    >
      <p className="text-[9px] font-semibold uppercase tracking-[0.1em] text-[var(--ql-subtle)]">
        {label}
      </p>
      <p className="ql-num mt-0.5 text-sm font-semibold text-[var(--ql-fg)]">{value}</p>
      {hint ? <p className="mt-0.5 text-[9px] text-[var(--ql-muted)]">{hint}</p> : null}
    </div>
  );
}

function FlagRow({ flag }: { flag: ForensicFlag }) {
  return (
    <li
      data-testid={`forensic-flag-${flag.code}`}
      className="rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface)] p-2"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-[11px] font-semibold leading-4">{flag.label}</p>
          {flag.value_display ? (
            <p className="ql-num mt-0.5 text-[10px] text-[var(--ql-muted)]">
              {flag.value_display}
            </p>
          ) : null}
        </div>
        <span
          data-testid={`forensic-severity-${flag.code}`}
          className={`shrink-0 rounded-full border px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-[0.06em] ${SEVERITY_CLASS[flag.severity] ?? SEVERITY_CLASS.na}`}
        >
          {SEVERITY_LABEL[flag.severity] ?? "N/A"}
        </span>
      </div>
      {flag.explanation ? (
        <p className="mt-1 text-[10px] leading-4 text-[var(--ql-muted)]">
          {flag.explanation}
        </p>
      ) : null}
    </li>
  );
}

export function FundamentalsPanel({ canonicalId, symbol }: FundamentalsPanelProps) {
  const [data, setData] = useState<FundamentalsPayload | null>(null);
  const [provenance, setProvenance] = useState<Provenance | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [peers, setPeers] = useState<PeerRow[]>([]);
  const [peerWarnings, setPeerWarnings] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (refresh: boolean, signal?: AbortSignal) => {
      setError(null);
      if (refresh) {
        setRefreshing(true);
      } else {
        setLoading(true);
        setData(null);
        setProvenance(null);
        setWarnings([]);
        setPeers([]);
        setPeerWarnings([]);
      }

      try {
        const [fundResult, peerResult] = await Promise.allSettled([
          fetchFundamentals(canonicalId, refresh, signal),
          fetchFundamentalPeers(canonicalId, signal),
        ]);
        if (signal?.aborted) return;

        if (fundResult.status === "fulfilled") {
          setData(fundResult.value.data);
          setProvenance(fundResult.value.provenance);
          setWarnings(fundResult.value.warnings ?? []);
        } else {
          throw fundResult.reason;
        }

        if (peerResult.status === "fulfilled") {
          setPeers(peerResult.value.data ?? []);
          setPeerWarnings(peerResult.value.warnings ?? []);
        } else {
          setPeers([]);
          setPeerWarnings([
            peerResult.reason instanceof Error
              ? peerResult.reason.message
              : "Peer comparison unavailable.",
          ]);
        }
      } catch (cause: unknown) {
        if (signal?.aborted) return;
        setError(
          cause instanceof Error
            ? cause.message
            : "Fundamentals could not be loaded.",
        );
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [canonicalId],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(false, controller.signal);
    return () => controller.abort();
  }, [load]);

  const banking = data ? isBankingSector(data) : false;
  const currency = data?.currency ?? "";

  return (
    <div data-testid="fundamentals-panel" className="flex min-h-0 flex-1 flex-col gap-3">
      <header className="flex items-start justify-between gap-2 border-b border-[var(--ql-border)] pb-2">
        <div className="min-w-0">
          <h2 className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-muted)]">
            Fundamentals &amp; Forensic Quality
          </h2>
          <p className="truncate text-xs font-semibold" title={canonicalId}>
            {symbol ? `${symbol} · ${canonicalId}` : canonicalId}
            {data?.sector ? ` · ${data.sector}` : ""}
            {currency ? ` · ${currency}` : ""}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load(true)}
          disabled={refreshing || loading}
          aria-label="Refresh fundamentals"
          title="Refresh fundamentals"
          className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-[var(--ql-border)] px-2 py-1 text-[10px] font-semibold text-[var(--ql-muted)] transition-colors hover:border-[var(--ql-accent)] hover:text-[var(--ql-fg)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] disabled:cursor-not-allowed disabled:opacity-50"
        >
          <RefreshCw
            size={11}
            aria-hidden="true"
            className={refreshing ? "animate-spin" : undefined}
          />
          Refresh
        </button>
      </header>

      <div className="flex flex-wrap items-center gap-2">
        <ProvenanceBadge provenance={provenance} />
        {data?.supported === false ? null : (
          <span className="text-[10px] text-[var(--ql-subtle)]">
            {provenance?.freshness === "cached"
              ? "Served from 24h DuckDB cache"
              : provenance
                ? "Statement data"
                : ""}
          </span>
        )}
      </div>

      {loading ? (
        <p
          data-testid="fundamentals-loading"
          className="rounded-lg border border-dashed border-[var(--ql-border)] px-2 py-3 text-[11px] text-[var(--ql-muted)]"
        >
          Loading fundamentals for {canonicalId}…
        </p>
      ) : null}

      {error ? (
        <div
          role="alert"
          data-testid="fundamentals-error"
          className="rounded-lg border border-[var(--ql-danger-border)] bg-[var(--ql-danger-soft)] px-2.5 py-2 text-[11px] leading-4 text-[var(--ql-danger)]"
        >
          {error}
        </div>
      ) : null}

      {!loading && data && data.supported === false ? (
        <div
          data-testid="fundamentals-non-equity"
          className="rounded-xl border border-dashed border-[var(--ql-border-strong)] bg-[var(--ql-surface-muted)] p-3"
        >
          <p className="text-xs font-semibold">Non-equity instrument</p>
          <p className="mt-1 text-[11px] leading-5 text-[var(--ql-muted)]">
            {data.note ??
              "Fundamentals & Forensic Quality apply to Indian and US Equities. Switch to an NSE or US listed equity to view statements, forensic flags, and historical valuation bands."}
          </p>
        </div>
      ) : null}

      {!loading && data && data.supported ? (
        <div className="ql-scroll flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto pr-1">
          {warnings.length > 0 ? (
            <ul
              data-testid="fundamentals-warnings"
              className="rounded-lg border border-[var(--ql-amber-border)] bg-[var(--ql-amber-soft)] px-2.5 py-2 text-[10px] leading-4 text-[var(--ql-amber)]"
            >
              {warnings.map((warning, index) => (
                <li key={`${warning}-${index}`}>{warning}</li>
              ))}
            </ul>
          ) : null}

          <section aria-labelledby="fundamentals-ratios-heading">
            <h3
              id="fundamentals-ratios-heading"
              className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-muted)]"
            >
              Key Ratios
            </h3>
            <div
              data-testid="fundamentals-ratios"
              className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-2"
            >
              <RatioCell
                ratio="roe_pct"
                label="ROE"
                value={formatPct(data.key_ratios.roe_pct)}
              />
              <RatioCell
                ratio="roce_pct"
                label="ROCE"
                value={formatPct(data.key_ratios.roce_pct)}
              />
              <RatioCell
                ratio="cfo_to_pat_pct"
                label="CFO / PAT (3Y)"
                value={formatPct(data.key_ratios.cfo_to_pat_pct)}
              />
              <RatioCell
                ratio="debt_to_equity"
                label="Debt / Equity"
                value={
                  banking
                    ? "N/A (banking)"
                    : formatX(data.key_ratios.debt_to_equity)
                }
                hint={banking ? "Not meaningful for lenders" : undefined}
              />
              <RatioCell
                ratio="interest_coverage"
                label="Interest Coverage"
                value={
                  banking
                    ? "N/A (banking)"
                    : formatX(data.key_ratios.interest_coverage)
                }
              />
              <RatioCell
                ratio="fcf_conversion_pct"
                label="FCF Conversion"
                value={formatPct(data.key_ratios.fcf_conversion_pct)}
              />
              <RatioCell
                ratio="revenue_cagr_3y_pct"
                label="Revenue CAGR (3Y)"
                value={formatPct(data.key_ratios.revenue_cagr_3y_pct)}
              />
              <RatioCell
                ratio="pat_cagr_3y_pct"
                label="PAT CAGR (3Y)"
                value={formatPct(data.key_ratios.pat_cagr_3y_pct)}
              />
            </div>
            {banking ? (
              <p
                data-testid="banking-leverage-note"
                className="mt-1.5 rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-2 py-1.5 text-[10px] leading-4 text-[var(--ql-muted)]"
              >
                N/A (banking): Debt/Equity and interest coverage are skipped for
                Banking and Financial sector lenders.
              </p>
            ) : null}
          </section>

          <PeriodTable
            caption="5Y Annual"
            periods={data.annual_periods}
            kind="annual"
          />
          <PeriodTable
            caption="8Q Quarterly"
            periods={data.quarterly_periods}
            kind="quarterly"
          />

          <section
            aria-labelledby="fundamentals-forensic-heading"
            data-testid="forensic-flags"
          >
            <h3
              id="fundamentals-forensic-heading"
              className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-muted)]"
            >
              Forensic Quality
            </h3>
            <ul className="mt-2 flex flex-col gap-2">
              {data.forensic_flags.map((flag) => (
                <FlagRow key={flag.code} flag={flag} />
              ))}
            </ul>
          </section>

          <section
            aria-labelledby="fundamentals-valuation-heading"
            data-testid="valuation-bands"
          >
            <h3
              id="fundamentals-valuation-heading"
              className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-muted)]"
            >
              Historical Valuation Band
            </h3>
            <div className="mt-2 flex flex-col gap-2">
              {data.valuation_bands.map((band) => (
                <ValuationBandRow key={band.metric} band={band} />
              ))}
            </div>
          </section>

          <section aria-labelledby="fundamentals-ownership-heading">
            <h3
              id="fundamentals-ownership-heading"
              className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-muted)]"
            >
              Ownership &amp; Insider Activity
            </h3>
            <div className="mt-2 grid grid-cols-2 gap-2">
              <div className="rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-2.5 py-2">
                <p className="text-[9px] font-semibold uppercase tracking-[0.1em] text-[var(--ql-subtle)]">
                  Promoter / Insider
                </p>
                <p className="ql-num mt-0.5 text-xs font-semibold">
                  {formatPct(data.ownership_summary.promoter_or_insider_pct)}
                </p>
              </div>
              <div className="rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-2.5 py-2">
                <p className="text-[9px] font-semibold uppercase tracking-[0.1em] text-[var(--ql-subtle)]">
                  Institutional
                </p>
                <p className="ql-num mt-0.5 text-xs font-semibold">
                  {formatPct(data.ownership_summary.institutional_pct)}
                </p>
              </div>
            </div>
            {data.ownership_summary.note ? (
              <p className="mt-1.5 text-[10px] leading-4 text-[var(--ql-muted)]">
                {data.ownership_summary.note}
              </p>
            ) : null}
          </section>

          <section
            aria-labelledby="fundamentals-peers-heading"
            data-testid="fundamentals-peers"
          >
            <div className="flex items-center justify-between gap-2">
              <h3
                id="fundamentals-peers-heading"
                className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-muted)]"
              >
                Peer Comparison
              </h3>
              {data.sector ? (
                <span className="text-[10px] text-[var(--ql-subtle)]">{data.sector}</span>
              ) : null}
            </div>

            {peerWarnings.length > 0 ? (
              <ul
                data-testid="peer-warnings"
                className="mt-1.5 rounded-lg border border-[var(--ql-amber-border)] bg-[var(--ql-amber-soft)] px-2.5 py-1.5 text-[10px] leading-4 text-[var(--ql-amber)]"
              >
                {peerWarnings.map((warning, index) => (
                  <li key={`${warning}-${index}`}>{warning}</li>
                ))}
              </ul>
            ) : null}

            {peers.length === 0 ? (
              <p className="mt-2 text-[11px] text-[var(--ql-muted)]">
                No same-sector peers available.
              </p>
            ) : (
              <div className="ql-scroll mt-2 overflow-x-auto">
                <table
                  data-testid="peers-table"
                  className="w-full min-w-[640px] border-collapse text-left text-[11px]"
                >
                  <thead>
                    <tr className="border-b border-[var(--ql-border)] text-[10px] uppercase tracking-[0.08em] text-[var(--ql-subtle)]">
                      <th scope="col" className="py-1.5 pr-2 font-semibold">Symbol</th>
                      <th scope="col" className="py-1.5 px-2 text-right font-semibold">ROE</th>
                      <th scope="col" className="py-1.5 px-2 text-right font-semibold">ROCE</th>
                      <th scope="col" className="py-1.5 px-2 text-right font-semibold">D/E</th>
                      <th scope="col" className="py-1.5 px-2 text-right font-semibold">CFO/PAT</th>
                      <th scope="col" className="py-1.5 px-2 text-right font-semibold">P/E</th>
                      <th scope="col" className="py-1.5 px-2 text-right font-semibold">EV/EBITDA</th>
                      <th scope="col" className="py-1.5 px-2 text-center font-semibold">P/E Zone</th>
                      <th scope="col" className="py-1.5 pl-2 text-center font-semibold">EV Zone</th>
                    </tr>
                  </thead>
                  <tbody>
                    {peers.map((row) => (
                      <tr
                        key={row.canonical_id}
                        data-testid={`peer-row-${row.canonical_id}`}
                        className={`border-b border-[var(--ql-border)]/60 last:border-b-0 ${
                          row.is_active ? "bg-[var(--ql-accent-soft)]/60" : ""
                        }`}
                      >
                        <th scope="row" className="py-1.5 pr-2 text-left font-medium">
                          <div className="flex items-center gap-1.5">
                            <span className="text-[11px] font-semibold text-[var(--ql-fg)]">
                              {row.symbol}
                            </span>
                            {row.is_active ? (
                              <span className="rounded-full border border-[var(--ql-accent)] bg-[var(--ql-accent-soft)] px-1 py-0.5 text-[8px] font-bold uppercase tracking-[0.06em] text-[var(--ql-accent)]">
                                Active
                              </span>
                            ) : null}
                            <span className="ql-num text-[9px] text-[var(--ql-subtle)]">
                              {row.cached
                                ? row.as_of
                                  ? `cached · ${row.as_of.slice(0, 10)}`
                                  : "cached"
                                : "not cached"}
                            </span>
                          </div>
                          <p className="truncate text-[9px] font-normal text-[var(--ql-subtle)]">
                            {row.name}
                          </p>
                        </th>
                        <td className="ql-num py-1.5 px-2 text-right">{formatPct(row.roe_pct)}</td>
                        <td className="ql-num py-1.5 px-2 text-right">{formatPct(row.roce_pct)}</td>
                        <td className="ql-num py-1.5 px-2 text-right">
                          {banking ? "N/A (banking)" : formatX(row.debt_to_equity)}
                        </td>
                        <td className="ql-num py-1.5 px-2 text-right">{formatPct(row.cfo_to_pat_pct)}</td>
                        <td className="ql-num py-1.5 px-2 text-right">{formatX(row.pe)}</td>
                        <td className="ql-num py-1.5 px-2 text-right">{formatX(row.ev_ebitda)}</td>
                        <td className="py-1.5 px-2 text-center">
                          <span
                            data-testid={`peer-pe-zone-${row.canonical_id}`}
                            className={`inline-block rounded-full border px-1.5 py-0.5 text-[8px] font-bold uppercase tracking-[0.06em] ${ZONE_CLASS[row.pe_zone] ?? ZONE_CLASS.na}`}
                          >
                            {ZONE_LABEL[row.pe_zone] ?? "N/A"}
                          </span>
                        </td>
                        <td className="py-1.5 pl-2 text-center">
                          <span
                            data-testid={`peer-ev-zone-${row.canonical_id}`}
                            className={`inline-block rounded-full border px-1.5 py-0.5 text-[8px] font-bold uppercase tracking-[0.06em] ${ZONE_CLASS[row.ev_ebitda_zone] ?? ZONE_CLASS.na}`}
                          >
                            {ZONE_LABEL[row.ev_ebitda_zone] ?? "N/A"}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      ) : null}
    </div>
  );
}

/** Alias kept for callers that refer to the dock's Fundamentals tab component. */
export const FundamentalsTab = FundamentalsPanel;

export default FundamentalsPanel;
